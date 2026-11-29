"""T13 UI tests — Drafts page suggestions flow via AppTest (faked LLM).

A probe script renders the real drafts page against a seeded database:
profile with raw resume + extracted profile, sample jobs, one saved
application. Tests cover the happy path, storage, and the unconfigured-LLM
error path.
"""

from __future__ import annotations

import json
from pathlib import Path

from streamlit.testing.v1 import AppTest

from careerpilot.db import init_db, get_connection
from careerpilot.repository import (
    create_application,
    create_profile,
    list_generated_documents,
    update_profile,
    upsert_job,
)
from careerpilot.pages import drafts as drafts_page
from tests.test_suggestions import FakeLlm, GOOD_SET, PROFILE, RESUME

REPO_ROOT = Path(__file__).resolve().parents[1]


def _probe_path(tmp_path, name="probe_drafts.py") -> str:
    probe = tmp_path / name
    probe.write_text(
        "import streamlit as st\n"
        "from careerpilot.pages.drafts import render\n"
        "render()\n"
    )
    return str(probe)


def _seed(db_path) -> None:
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        profile_id = create_profile(
            conn, raw_resume_text="\n".join(RESUME.splitlines())
        )
        update_profile(conn, profile_id, name="Jane Doe", extracted=PROFILE)
        job_id = upsert_job(
            conn,
            source="sample",
            external_id="t13-job-1",
            title="Data Analyst",
            remote=False,
            company="Acme Corp",
            location="Denver CO",
            description="SQL, Tableau dashboards, marketing analytics. 15 managers.",
        )
        create_application(conn, profile_id=profile_id, job_id=job_id, status="saved")
    finally:
        conn.close()


def test_drafts_page_shows_empty_state_without_saved_jobs(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    init_db(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    assert not at.exception, at.exception
    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "No saved jobs yet" in text


def test_generate_suggestions_full_flow(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    _seed(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    fake = FakeLlm(GOOD_SET)
    monkeypatch.setattr(drafts_page, "from_settings", lambda: fake)

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    assert not at.exception, at.exception
    assert at.selectbox  # the saved-job picker

    at.button(key="generate_suggestions_btn").click().run()
    assert not at.exception, at.exception
    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "Bullet rewrites" in text
    assert "Built Tableau dashboards for 15 marketing managers" in text  # original
    assert "Designed Tableau dashboards adopted by 15 marketing managers" in text  # rewrite
    assert "Gaps — add only if true for you" in text
    assert "dbt (add only if true for you)" in text
    assert "Reordering advice" in text
    assert len(fake.calls) == 1

    conn = get_connection(db_path)
    try:
        docs = list_generated_documents(conn, profile_id=1, kind="resume_suggestions")
    finally:
        conn.close()
    assert len(docs) == 1
    content = json.loads(docs[0]["content"])
    assert content["bullet_rewrites"][0]["rewritten"].startswith("Designed")
    assert docs[0]["model"] is not None


def test_generated_suggestions_survive_rerun(monkeypatch, tmp_path):
    """After generating, a plain rerun re-shows the stored draft instead of
    losing it (regression: results used to vanish on the next interaction)."""
    db_path = tmp_path / "test.db"
    _seed(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    fake = FakeLlm(GOOD_SET, GOOD_SET)  # generation happens only on the click run
    monkeypatch.setattr(drafts_page, "from_settings", lambda: fake)

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    at.button(key="generate_suggestions_btn").click().run()
    assert not at.exception, at.exception
    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "Bullet rewrites" in text

    # Rerun WITHOUT clicking the button: the stored draft must reappear.
    at.run()
    assert not at.exception, at.exception
    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "Bullet rewrites" in text
    assert "Showing your most recent suggestions" in text
    assert len(fake.calls) == 1  # no second LLM call on the plain rerun


def test_generate_without_llm_config_shows_clean_error(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    _seed(db_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    # No LLM env vars -> from_settings raises LlmError.

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = 1
    at.run()
    at.button(key="generate_suggestions_btn").click().run()
    assert not at.exception, at.exception
    text = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "not configured" in text or "LLM" in text
    assert "Factuality flag" not in text
