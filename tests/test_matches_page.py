"""Matches page AppTest — offline (LLM forced unconfigured -> deterministic)."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from careerpilot import matching, repository
from careerpilot.db import get_connection, init_db

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = str(REPO_ROOT / "app.py")


def _seed(monkeypatch, tmp_path):
    """Tmp database with one profile, one resume and one job; LLM disabled."""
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
    repository.upsert_job(
        conn,
        source="sample",
        external_id="j1",
        title="Backend Engineer",
        company="Acme",
        description="Backend engineer. Requires Python, Docker and PostgreSQL.",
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
