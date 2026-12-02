"""Drafts page fixes: right job for suggestions, saved letters come back,
Generate buttons disabled while working, no leftover progress bar.

Before: suggestions looked up the APPLICATION id as a JOB id (wrong job or
"no longer in the database"); saved cover letters never reappeared after a
refresh; and with no feedback during the 30-90 s AI call, a second click
restarted the generation.
"""

from __future__ import annotations

import json

from streamlit.testing.v1 import AppTest

from careerpilot import state
from careerpilot.db import get_connection, init_db
from careerpilot.pages import drafts as drafts_page
from careerpilot.repository import (
    create_application,
    create_generated_document,
    create_profile,
    list_generated_documents,
    update_profile,
    upsert_job,
)
from tests.test_drafts_page import _probe_path
from tests.test_suggestions import GOOD_SET, PROFILE, RESUME, FakeLlm

LETTER = json.dumps({"letter": "Dear Hiring Team,\n\nI would like to apply.", "used_resume_items": ["SQL"]})


def _seed_mismatched_ids(db_path):
    """Two jobs, one saved application for the SECOND job: application id 1, job id 2."""
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        profile_id = create_profile(conn, raw_resume_text=RESUME)
        update_profile(conn, profile_id, name="Jane Doe", extracted=PROFILE)
        upsert_job(conn, source="sample", external_id="j-1", title="Unsaved Job", company="Nope Inc",
                   description="Not the one.")
        saved_job = upsert_job(conn, source="sample", external_id="j-2", title="Data Analyst",
                               company="Acme Corp", description="SQL and Tableau dashboards.")
        app_id = create_application(conn, profile_id=profile_id, job_id=saved_job, status="saved")
    finally:
        conn.close()
    assert (app_id, saved_job) == (1, 2)
    return profile_id, saved_job


def _page(monkeypatch, tmp_path, db_path, profile_id):
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = profile_id
    at.run()
    assert not at.exception, at.exception
    return at


def _text(at):
    return " ".join(str(getattr(el, "value", "")) for el in at.main)


def _docs(db_path, profile_id, kind):
    conn = get_connection(db_path)
    try:
        return list_generated_documents(conn, profile_id=profile_id, kind=kind)
    finally:
        conn.close()


# --- resume suggestions -------------------------------------------------------------


def test_suggestions_use_the_saved_job_not_the_application_id(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    profile_id, saved_job = _seed_mismatched_ids(db_path)
    fake = FakeLlm(GOOD_SET)
    monkeypatch.setattr(drafts_page, "from_settings", lambda: fake)
    at = _page(monkeypatch, tmp_path, db_path, profile_id)

    at.button(key="generate_suggestions_btn").click().run()
    assert not at.exception, at.exception
    assert "Data Analyst" in fake.calls[0][1]["content"]  # the saved job went to the AI
    assert "Unsaved Job" not in fake.calls[0][1]["content"]
    docs = _docs(db_path, profile_id, "resume_suggestions")
    assert [d["job_id"] for d in docs] == [saved_job]


def test_suggestions_button_is_re_enabled_after_a_run(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    profile_id, _ = _seed_mismatched_ids(db_path)
    fake = FakeLlm(GOOD_SET)
    monkeypatch.setattr(drafts_page, "from_settings", lambda: fake)
    at = _page(monkeypatch, tmp_path, db_path, profile_id)
    at.button(key="generate_suggestions_btn").click().run()
    assert at.button(key="generate_suggestions_btn").disabled is False
    assert not at.get("progress")
    at.run()
    assert len(fake.calls) == 1  # a rerun does not generate again


# --- cover letters --------------------------------------------------------------------


def _fake_letter_client(monkeypatch, *responses):
    fake = FakeLlm(*responses)
    monkeypatch.setattr(drafts_page, "_llm_client", lambda: (fake, "fake-model"))
    return fake


def test_cover_letter_appears_in_the_editor_and_button_comes_back(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    profile_id, saved_job = _seed_mismatched_ids(db_path)
    fake = _fake_letter_client(monkeypatch, LETTER)
    at = _page(monkeypatch, tmp_path, db_path, profile_id)

    at.button(key="generate_cover_letter").click().run()
    assert not at.exception, at.exception
    assert len(fake.calls) == 1
    assert at.text_area(key=drafts_page.LETTER_EDITOR_KEY).value.startswith("Dear Hiring Team")
    assert "it is in the editor below" in _text(at)
    assert at.button(key="generate_cover_letter").disabled is False
    assert not [b for b in at.button if b.key == "generate_cover_letter_busy"]
    assert not at.get("progress")
    assert [d["job_id"] for d in _docs(db_path, profile_id, "cover_letter")] == [saved_job]


def test_saved_letter_comes_back_in_a_fresh_session(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    profile_id, saved_job = _seed_mismatched_ids(db_path)
    conn = get_connection(db_path)
    try:
        create_generated_document(conn, profile_id=profile_id, job_id=saved_job, kind="cover_letter",
                                  content="Older letter", model="m")
        create_generated_document(conn, profile_id=profile_id, job_id=saved_job, kind="cover_letter",
                                  content="Newest saved letter", model="m")
    finally:
        conn.close()
    at = _page(monkeypatch, tmp_path, db_path, profile_id)
    assert at.text_area(key=drafts_page.LETTER_EDITOR_KEY).value == "Newest saved letter"
    assert "most recent saved letter" in _text(at)


def test_failed_cover_letter_shows_error_and_re_enables(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    profile_id, _ = _seed_mismatched_ids(db_path)
    _fake_letter_client(monkeypatch)  # no canned answers: the call fails
    at = _page(monkeypatch, tmp_path, db_path, profile_id)
    at.button(key="generate_cover_letter").click().run()
    assert not at.exception
    assert at.error
    assert at.button(key="generate_cover_letter").disabled is False
    assert not at.get("progress")


def test_pending_cover_letter_request_runs_once(monkeypatch, tmp_path):
    """What a second click used to cause: one generation, then the request is cleared."""
    db_path = tmp_path / "test.db"
    profile_id, _ = _seed_mismatched_ids(db_path)
    fake = _fake_letter_client(monkeypatch, LETTER, LETTER)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = profile_id
    at.session_state["draft_generation_requested_cover_letter"] = True
    at.run()
    at.run()
    assert len(fake.calls) == 1
