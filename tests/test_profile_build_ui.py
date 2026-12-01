"""T08 UI tests — Profile page build flow via Streamlit AppTest.

The LLM is faked by patching the page's ``from_settings`` import, so these
tests exercise the real UI (upload -> build -> stored -> form shown) with
no network. The unconfigured path is also covered.
"""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
from streamlit.testing.v1 import AppTest

from careerpilot.db import get_connection
from careerpilot.pages import profile as profile_page
from tests.test_profiling import FakeLlm, GOOD_LINKEDIN, GOOD_PROFILE, GOOD_ROLES, LINKEDIN, RESUME

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = str(REPO_ROOT / "app.py")


def _pdf_bytes(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    try:
        page = doc.new_page()
        for offset, line in enumerate(lines, start=1):
            page.insert_text((72, 72 * offset), line)
        return doc.tobytes()
    finally:
        doc.close()


def _upload_resume(at) -> None:
    at.file_uploader[0].set_value(("resume.pdf", _pdf_bytes(list(map(str, RESUME.splitlines()))), "application/pdf"))
    at.run()


def test_build_without_llm_config_shows_clean_error(monkeypatch, tmp_path):
    """No LLM env vars -> readable st.error, app keeps running."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    _upload_resume(at)
    assert not at.exception
    at.button(key="build_profile_btn").click().run()
    assert not at.exception
    text = " ".join(str(getattr(e, "value", "")) for e in at.main)
    assert "not configured" in text or "LLM" in text


def test_build_stores_profile_and_roles_and_shows_form(monkeypatch, tmp_path):
    """Full happy path with a patched fake LLM: 3 LLM calls, DB rows set,
    editable form rendered with extracted values."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    fake = FakeLlm(GOOD_PROFILE, GOOD_LINKEDIN, GOOD_ROLES)
    monkeypatch.setattr(profile_page, "from_settings", lambda: fake)

    at = AppTest.from_file(APP, default_timeout=30).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    _upload_resume(at)
    assert not at.exception

    # Provide LinkedIn by pasted text.
    at.text_area[0].set_value(LINKEDIN)
    at.run()
    at.button(key="build_profile_btn").click().run()
    assert not at.exception, at.exception

    text = " ".join(str(getattr(e, "value", "")) for e in at.main)
    assert "Your AI profile is ready" in text
    assert "3 target roles inferred" in text
    assert fake.calls  # the fake LLM was actually used
    assert len(fake.calls) == 3  # resume extract + linkedin extract + roles

    # Persisted: extracted + roles + raw linkedin text.
    conn = get_connection(tmp_path / "test.db")
    try:
        row = conn.execute("SELECT * FROM profiles WHERE id = 1").fetchone()
    finally:
        conn.close()
    extracted = json.loads(row["extracted_json"])
    roles = json.loads(row["target_roles_json"])
    assert extracted["name"] == "Jane Doe"
    assert extracted["skills"] == ["SQL", "Python", "Tableau", "A/B Testing"]
    assert len(roles) == 3
    assert row["raw_linkedin_text"] is not None

    # Editable form is shown with the extracted name prefilled.
    assert "Edit your profile" in text
    name_inputs = [e for e in at.text_input if e.label == "Name"]
    assert name_inputs and name_inputs[0].value == "Jane Doe"
    assert at.warning  # merged-source disagreements are surfaced


def test_build_resume_only_uses_two_llm_calls(monkeypatch, tmp_path):
    """No LinkedIn -> resume extract + roles only, no mismatch warnings."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    fake = FakeLlm(GOOD_PROFILE, GOOD_ROLES)
    monkeypatch.setattr(profile_page, "from_settings", lambda: fake)

    at = AppTest.from_file(APP, default_timeout=30).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    _upload_resume(at)
    at.button(key="build_profile_btn").click().run()
    assert not at.exception
    assert len(fake.calls) == 2
    conn = get_connection(tmp_path / "test.db")
    try:
        row = conn.execute("SELECT * FROM profiles WHERE id = 1").fetchone()
    finally:
        conn.close()
    assert row["raw_linkedin_text"] is None
