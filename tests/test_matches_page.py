"""Matches page AppTest — offline (LLM forced unconfigured -> deterministic)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from careerpilot import matching, repository
from careerpilot.db import get_connection, init_db

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = str(REPO_ROOT / "app.py")


def _pdf_bytes(lines: list[str]) -> bytes:
    """Build a one-page PDF whose text layer contains *lines*."""
    import pymupdf

    doc = pymupdf.open()
    try:
        page = doc.new_page()
        for offset, line in enumerate(lines, start=1):
            page.insert_text((72, 72 * offset), line)
        return doc.tobytes()
    finally:
        doc.close()


def _seed(monkeypatch, tmp_path, extra_jobs=()):
    """Tmp database with one profile, one resume and a job (plus extra jobs); LLM disabled."""
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("LLM_API_KEY", "")  # force the deterministic path (no network)
    init_db(db_path)
    conn = get_connection(db_path)
    profile_id = repository.create_profile(conn, name="Ada Lovelace")
    repository.create_resume(
        conn,
        profile_id=profile_id,
        filename="cv.pdf",
        file_type="pdf",
        raw_text="Python developer skilled in SQL, FastAPI and pytest.",
        parser="pymupdf",
    )
    first_job = repository.upsert_job(
        conn,
        source="sample",
        external_id="j1",
        title="Backend Engineer",
        company="Acme",
        description="Backend engineer. Requires Python, Docker and PostgreSQL.",
    )
    for external_id, title, company, description in extra_jobs:
        repository.upsert_job(
            conn, source="sample", external_id=external_id,
            title=title, company=company, description=description,
        )
    conn.close()
    return profile_id


def _run_matches(profile_id: int | None = None) -> AppTest:
    def _script():
        # Real import inside the script body: render() then executes with the
        # page module's own globals (from_function does not copy closures).
        from careerpilot.pages.matches import render

        render()

    at = AppTest.from_function(_script)
    if profile_id is not None:
        at.session_state["current_profile_id"] = profile_id
    return at.run()


def _main_text(at) -> str:
    return " ".join(str(getattr(element, "value", "")) for element in at.main)


def test_matches_page_shows_score(monkeypatch, tmp_path):
    profile_id = _seed(monkeypatch, tmp_path)
    at = _run_matches(profile_id)
    assert not at.exception
    main = _main_text(at)
    assert "Backend Engineer" in main
    assert "Matching qualifications" in main
    assert "Missing skills" in main
    assert "Advisory estimate" in main
    assert "Why this score?" in main

    metric = at.metric[0]
    assert metric.label == "Compatibility score"
    expected = matching.deterministic_match(
        "Python developer skilled in SQL, FastAPI and pytest.",
        "Backend Engineer\nBackend engineer. Requires Python, Docker and PostgreSQL.",
    ).score
    assert metric.value == f"{expected}/100"


def test_matches_page_requires_profile(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = _run_matches()
    assert not at.exception
    assert "Upload your resume on the Profile page first" in _main_text(at)


def test_matches_page_requires_resume(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    init_db(db_path)  # tables exist but nothing was uploaded
    at = _run_matches(profile_id=999)
    assert not at.exception
    main = _main_text(at)
    assert "Upload a resume" in main or "not ready" in main


# --- T16 phase 2: workflow, idempotency, rendering, sanitization -------------


def _db_counts(db_path):
    conn = get_connection(db_path)
    try:
        return {
            "profiles": conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0],
            "resumes": conn.execute("SELECT COUNT(*) FROM resumes").fetchone()[0],
            "matches": conn.execute("SELECT COUNT(*) FROM matches").fetchone()[0],
        }
    finally:
        conn.close()


def test_complete_workflow_upload_to_saved_match(monkeypatch, tmp_path):
    """Upload resume -> select job -> generate match -> display -> saved to SQLite."""
    import re

    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("LLM_API_KEY", "")

    # Step 1: upload a resume through the real app (default Profile page).
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    at.file_uploader[0].set_value(
        ("resume.pdf", _pdf_bytes(["Python developer", "SQL, FastAPI"]), "application/pdf")
    )
    at.run()
    assert not at.exception
    main = " ".join(str(getattr(element, "value", "")) for element in at.main)
    match_id = re.search(r"Resume stored for profile #(\d+)\.",
                         " ".join(str(getattr(element, "value", "")) for element in at.main))
    assert match_id is not None, f"no stored-profile message in: {main[:200]}"
    profile_id = int(match_id.group(1))
    assert _db_counts(db_path) == {"profiles": 1, "resumes": 1, "matches": 0}

    # Step 2: seed a job, then select it and generate the match on the Matches page.
    conn = get_connection(db_path)
    repository.upsert_job(
        conn, source="sample", external_id="j1", title="Backend Engineer", company="Acme",
        description="Requires Python, Docker and PostgreSQL.",
    )
    conn.close()

    at = _run_matches(profile_id)
    assert not at.exception
    main = _main_text(at)
    assert "Backend Engineer" in main
    assert "Why this score?" in main
    assert at.metric[0].label == "Compatibility score"
    assert at.metric[0].value.endswith("/100")

    # Step 3: the verdict was saved (1 row), with job details joined.
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT m.score, j.title, j.company FROM matches m "
            "JOIN jobs j ON j.id = m.job_id"
        ).fetchone()
        score_from_page = at.metric[0].value
        assert f"{row['score']}/100" == score_from_page
        assert row["title"] == "Backend Engineer"
        assert row["company"] == "Acme"
    finally:
        conn.close()
    assert _db_counts(db_path)["matches"] == 1


def test_rerunning_matches_updates_not_duplicates(monkeypatch, tmp_path):
    profile_id = _seed(monkeypatch, tmp_path)
    _run_matches(profile_id)
    _run_matches(profile_id)  # same profile+job, re-rendered
    assert _db_counts(tmp_path / "test.db")["matches"] == 1


def test_two_jobs_create_two_match_rows(monkeypatch, tmp_path):
    profile_id = _seed(
        monkeypatch, tmp_path,
        extra_jobs=[("j2", "Data Scientist", "Beta", "Python stats and ML")],
    )
    at = _run_matches(profile_id)
    assert not at.exception
    assert _db_counts(tmp_path / "test.db")["matches"] == 1  # default = newest job (job 2)

    # Select the OTHER job and match again -> a second, separate row.
    at.selectbox[0].select("1 — Backend Engineer @ Acme")
    at.run()
    assert not at.exception
    assert _db_counts(tmp_path / "test.db")["matches"] == 2


def test_perfect_overlap_shows_great_fit(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    monkeypatch.setenv("LLM_API_KEY", "")
    init_db(db_path)
    conn = get_connection(db_path)
    profile_id = repository.create_profile(conn, name="Perfect Candidate")
    repository.create_resume(
        conn, profile_id=profile_id, filename="cv.pdf", file_type="pdf",
        raw_text="Backend Engineer with Python, Docker and PostgreSQL experience.", parser="pymupdf",
    )
    repository.upsert_job(
        conn, source="sample", external_id="j1", title="Backend Engineer", company="Acme",
        description="Requires Python, Docker and PostgreSQL.",
    )
    conn.close()

    at = _run_matches(profile_id)
    assert not at.exception
    main = _main_text(at)
    assert at.metric[0].value == "100/100"
    assert "None — great fit!" in main


def test_database_error_message_is_sanitized(monkeypatch, tmp_path):
    """A broken database shows a generic message, never raw exception details."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "broken.db"))
    at = _run_matches(profile_id=1)
    assert not at.exception
    main = _main_text(at)
    assert "not ready" in main
    assert "OperationalError" not in main
    assert "no such table" not in main
