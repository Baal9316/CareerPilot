"""Bug-hunt regressions (T08): draft restore, stale invalidation, and the
add-role/pending-role save flow — all through AppTest with a faked LLM."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
from streamlit.testing.v1 import AppTest

from careerpilot.db import get_connection, init_db
from careerpilot.repository import create_profile, update_profile
from careerpilot.pages import profile as profile_page
from tests.test_profiling import FakeLlm, GOOD_PROFILE, GOOD_ROLES, RESUME

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = str(REPO_ROOT / "app.py")

EXTRACTED = {
    "name": "Jane Doe",
    "headline": "Data Analyst | SQL, Python, Tableau",
    "contacts": {"email": "jane.doe@example.com"},
    "summary": "Analyst.",
    "skills": ["SQL", "Python"],
    "open_to_roles": [],
    "education": [{"school": "CU Boulder", "degree": "BS", "dates": "2018-2022", "source": "resume"}],
    "experience": [
        {
            "employer": "Acme Corp",
            "title": "Data Analyst",
            "dates": "2022-2024",
            "bullets": ["Built dashboards"],
            "source": "resume",
        }
    ],
}

ROLES = [
    {"title": "Data Analyst", "seniority": "mid", "industries": ["tech"], "evidence": ["skills"]},
    {"title": "BI Analyst", "seniority": "mid", "industries": ["tech"], "evidence": ["dashboards"]},
    {"title": "Data Scientist", "seniority": "junior", "industries": ["tech"], "evidence": []},
]


def _pdf_bytes(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    try:
        page = doc.new_page()
        for offset, line in enumerate(lines, start=1):
            page.insert_text((72, 72 * offset), line)
        return doc.tobytes()
    finally:
        doc.close()


def _seed_profile(db_path) -> int:
    """Create a profile row that looks like one built and saved by T08."""
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        profile_id = create_profile(
            conn,
            raw_resume_text="\n".join(RESUME.splitlines()),
        )
        update_profile(
            conn,
            profile_id,
            name="Jane Doe",
            email="jane.doe@example.com",
            extracted=EXTRACTED,
            target_roles=ROLES,
        )
    finally:
        conn.close()
    return profile_id


def test_fresh_session_restores_saved_profile(monkeypatch, tmp_path):
    """No LLM, no build click: an existing extracted profile is restored
    from SQLite and shown as the editable form."""
    db_path = tmp_path / "test.db"
    profile_id = _seed_profile(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["current_profile_id"] = profile_id
    at.run()
    assert not at.exception
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    assert not at.exception
    text = text_of(at)
    assert "Edit your profile" in text
    name_inputs = [e for e in at.text_input if e.label == "Name"]
    assert name_inputs and name_inputs[0].value == "Jane Doe"
    assert at.button(key="build_profile_btn")  # rebuild stays reachable


def test_new_resume_upload_does_not_restore_stale_draft(monkeypatch, tmp_path):
    """Uploading a different resume after a saved build must NOT show the
    old profile — the build UI appears instead (stale draft invalidated)."""
    db_path = tmp_path / "test.db"
    profile_id = _seed_profile(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    at = AppTest.from_file(APP, default_timeout=30)
    at.session_state["current_profile_id"] = profile_id
    at.run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    assert "Edit your profile" in text_of(at)  # restored first

    # New, different resume -> stored to the same profile, draft invalidated.
    at.file_uploader[0].set_value(
        ("new_resume.pdf", _pdf_bytes(["Completely New Career Path Resume"]), "application/pdf")
    )
    at.run()
    assert not at.exception
    text = text_of(at)
    assert "Edit your profile" not in text
    assert at.button(key="build_profile_btn")  # fresh build offered instead


def test_add_role_is_saved_once_and_consumed(monkeypatch, tmp_path):
    """A role added via the pending-role flow is stored, and the pending
    value is consumed so the next save does not re-add it."""
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    fake = FakeLlm(GOOD_PROFILE, GOOD_ROLES)
    monkeypatch.setattr(profile_page, "from_settings", lambda: fake)

    at = AppTest.from_file(APP, default_timeout=30).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    at.file_uploader[0].set_value(
        ("resume.pdf", _pdf_bytes(list(map(str, RESUME.splitlines()))), "application/pdf")
    )
    at.run()
    at.button(key="build_profile_btn").click().run()
    assert not at.exception

    # Simulate the add-role flow (button + rerun are Streamlit plumbing):
    at.session_state["pending_role"] = "Chief AI Officer"
    at.run()
    save = [b for b in at.button if b.label == "Save profile"]
    assert save, "Save profile button not found"
    save[0].click().run()
    assert not at.exception
    assert "pending_role" not in at.session_state  # consumed on save

    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT target_roles_json FROM profiles WHERE id = 1").fetchone()
    finally:
        conn.close()
    roles = json.loads(row["target_roles_json"])
    assert len(roles) == 4
    assert any(r["title"] == "Chief AI Officer" for r in roles)

    # Saving again without a new pending role must not re-add anything.
    save = [b for b in at.button if b.label == "Save profile"]
    save[0].click().run()
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT target_roles_json FROM profiles WHERE id = 1").fetchone()
    finally:
        conn.close()
    assert len(json.loads(row["target_roles_json"])) == 4


def text_of(at) -> str:
    return " ".join(str(getattr(e, "value", "")) for e in at.main)
