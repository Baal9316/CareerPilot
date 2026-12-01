"""T22 UI tests — Networking page contact-import flow via AppTest (faked LLM).

Covers: paste -> extract -> editable preview -> save to SQLite; duplicate
warning on a second identical import; and the unconfigured-LLM error path.
"""

from __future__ import annotations

from pathlib import Path

from streamlit.testing.v1 import AppTest

from careerpilot.db import init_db, get_connection
from careerpilot.repository import create_profile, update_profile, list_contacts
from careerpilot.pages import networking as networking_page
from tests.test_contact_import import FakeLlm, GOOD_CONTACT, USER_PROFILE

REPO_ROOT = Path(__file__).resolve().parents[1]


def _probe_path(tmp_path) -> str:
    probe = tmp_path / "probe_networking.py"
    probe.write_text(
        "import streamlit as st\n"
        "from careerpilot.pages.networking import render\n"
        "render()\n"
    )
    return str(probe)


def _seed(db_path) -> None:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        profile_id = create_profile(conn, raw_resume_text="Jane Doe\nData Analyst\nSQL Python\nAcme Corp")
        update_profile(conn, profile_id, extracted=USER_PROFILE)
    finally:
        conn.close()


def test_extract_preview_save_flow(monkeypatch, tmp_path):
    """Paste -> Extract -> editable preview -> Save -> contact row in SQLite."""
    db_path = tmp_path / "test.db"
    _seed(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    fake = FakeLlm(GOOD_CONTACT)
    monkeypatch.setattr(networking_page, "from_settings", lambda: fake)

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    assert not at.exception, at.exception

    at.text_area(key="contact_paste").set_value("Priya Sharma — Senior Product Manager at Northwind, Denver CO. Education: CU Boulder MBA.")
    at.run()
    at.button(key="extract_contact_btn").click().run()
    assert not at.exception, at.exception
    assert len(fake.calls) == 1

    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "Review the extracted contact" in text
    name_inputs = [e for e in at.text_input if e.label == "Name"]
    assert name_inputs and name_inputs[0].value == "Priya Sharma"

    # User types a LinkedIn URL (never fetched, just stored).
    url_input = [e for e in at.text_input if e.label.startswith("LinkedIn URL")]
    url_input[0].set_value("https://www.linkedin.com/in/priya-sharma")
    save = [b for b in at.button if b.label == "Save contact"]
    save[0].click().run()
    assert not at.exception, at.exception

    conn = get_connection(db_path)
    try:
        contacts = list_contacts(conn)
    finally:
        conn.close()
    assert len(contacts) == 1
    assert contacts[0]["name"] == "Priya Sharma"
    assert contacts[0]["company"] == "Northwind"
    assert contacts[0]["linkedin_url"].endswith("priya-sharma")
    assert contacts[0]["shared_background"] == ["Both studied at CU Boulder", "Both have experience with analytics"]


def test_duplicate_import_warns_and_saves(monkeypatch, tmp_path):
    """Importing the same person twice shows a warning but still allows saving."""
    db_path = tmp_path / "test.db"
    _seed(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    fake = FakeLlm(GOOD_CONTACT, GOOD_CONTACT)
    monkeypatch.setattr(networking_page, "from_settings", lambda: fake)

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    at.text_area(key="contact_paste").set_value("Priya Sharma at Northwind, Denver.")
    at.run()
    at.button(key="extract_contact_btn").click().run()
    [b for b in at.button if b.label == "Save contact"][0].click().run()
    assert not at.exception, at.exception

    # Second import of the same person.
    at.text_area(key="contact_paste").set_value("Priya Sharma, Senior Product Manager, Northwind.")
    at.run()
    at.button(key="extract_contact_btn").click().run()
    assert not at.exception, at.exception
    # The duplicate warning renders when the save is submitted.
    [b for b in at.button if b.label == "Save contact"][0].click().run()
    assert not at.exception, at.exception
    assert any("already exists" in w.value for w in at.warning)
    conn = get_connection(db_path)
    try:
        assert len(list_contacts(conn)) == 2
    finally:
        conn.close()


def test_extract_without_llm_shows_clean_error(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    _seed(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    # No LLM env vars -> from_settings raises LlmError.

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    at.text_area(key="contact_paste").set_value("Priya Sharma at Northwind.")
    at.run()
    at.button(key="extract_contact_btn").click().run()
    assert not at.exception, at.exception
    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "not configured" in text or "LLM" in text


def test_extract_without_source_shows_clean_error(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    _seed(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    fake = FakeLlm(GOOD_CONTACT)
    monkeypatch.setattr(networking_page, "from_settings", lambda: fake)

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    at.button(key="extract_contact_btn").click().run()
    assert not at.exception, at.exception
    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "Paste profile text or upload a PDF first" in text
    assert fake.calls == []
