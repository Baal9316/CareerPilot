"""Networking build-out tests (tasks 21/23): meetings, outcomes, follow-ups,
the referral query, and the three-tab page via AppTest probe."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from careerpilot import followups, repository
from careerpilot.db import get_connection, init_db

REPO_ROOT = Path(__file__).resolve().parents[1]
TODAY = date.today()


# --- helpers ----------------------------------------------------------------


def _seed_profile_and_job(conn) -> tuple[int, int]:
    profile_id = repository.create_profile(conn, name="Sylvie Newman", desired_title="Data Analyst")
    job_id = repository.upsert_job(
        conn,
        source="sample",
        external_id="net-ref-1",
        title="Data Analyst",
        company="BluePeak Analytics",
        location="Denver, CO",
        description="SQL and dashboards.",
    )
    return profile_id, job_id


# --- repository: meetings, outcomes, follow-ups, referrals -------------------


def test_meeting_add_and_list(conn_factory):
    conn = conn_factory()
    contact_id = repository.create_contact(conn, name="Jordan Lee", company="BluePeak")
    repository.add_meeting(
        conn,
        contact_id=contact_id,
        meeting_date="2026-11-10",
        meeting_type="coffee_chat",
        notes="Talked about the data team.",
    )
    repository.add_meeting(
        conn,
        contact_id=contact_id,
        meeting_date="2026-11-20",
        meeting_type="event",
        notes="Saw them at the career fair.",
    )
    meetings = repository.list_meetings(conn, contact_id=contact_id)
    assert [m["meeting_date"] for m in meetings] == ["2026-11-20", "2026-11-10"]  # newest first
    assert meetings[0]["meeting_type"] == "event"


def test_meeting_rejects_unknown_type(conn_factory):
    conn = conn_factory()
    contact_id = repository.create_contact(conn, name="A", company="B")
    with pytest.raises(ValueError, match="meeting type"):
        repository.add_meeting(conn, contact_id=contact_id, meeting_date="2026-11-10", meeting_type="lunch")


def test_outcome_update_roundtrip_and_validation(conn_factory):
    conn = conn_factory()
    profile_id, job_id = _seed_profile_and_job(conn)
    application_id = repository.create_application(conn, profile_id=profile_id, job_id=job_id)
    contact_id = repository.create_contact(conn, name="Jordan Lee", company="BluePeak")
    assert repository.update_contact_outcome(
        conn,
        contact_id,
        referral_status="offered",
        next_step="Follow up Thursday",
        linked_application_id=application_id,
    )
    contact = repository.get_contact(conn, contact_id)
    assert contact is not None
    assert contact["referral_status"] == "offered"
    assert contact["next_step"] == "Follow up Thursday"
    assert contact["linked_application_id"] == application_id
    with pytest.raises(ValueError, match="referral status"):
        repository.update_contact_outcome(conn, contact_id, referral_status="maybe")


def test_follow_up_queue_order_and_marking(conn_factory):
    conn = conn_factory()
    first = repository.create_contact(conn, name="Zoe", company="Acme")
    second = repository.create_contact(conn, name="Ada", company="Beta")
    one = repository.create_follow_up(conn, contact_id=first, due_date="2026-11-05")
    two = repository.create_follow_up(conn, contact_id=second, due_date="2026-11-25")
    queue = repository.list_follow_ups(conn)
    assert [item["id"] for item in queue] == [one, two]  # soonest first
    assert queue[0]["contact_name"] == "Zoe"
    assert repository.mark_follow_up(conn, one, "sent")
    marked = repository.get_follow_up(conn, one)
    assert marked is not None and marked["status"] == "sent"
    with pytest.raises(ValueError):
        repository.mark_follow_up(conn, two, "maybe")


def test_referral_statuses_maps_job_to_status(conn_factory):
    conn = conn_factory()
    profile_id, job_id = _seed_profile_and_job(conn)
    application_id = repository.create_application(conn, profile_id=profile_id, job_id=job_id, status="interviewing")
    contact = repository.create_contact(conn, name="Jordan Lee", company="BluePeak", referral_status="offered")
    repository.update_contact_outcome(conn, contact, linked_application_id=application_id)
    # A contact with status 'none' must not produce a badge.
    repository.create_contact(conn, name="Nobody", company="Elsewhere")
    referrals = repository.referral_statuses(conn, profile_id=profile_id)
    assert referrals == {job_id: "offered"}


def test_followup_draft_hook(conn_factory):
    conn = conn_factory()
    contact_id = repository.create_contact(conn, name="Jordan Lee", company="BluePeak")
    follow_up_id = repository.create_follow_up(conn, contact_id=contact_id, due_date="2026-11-30")
    assert followups.open_follow_up_draft(conn, follow_up_id) is None  # task 24 not built
    repository.set_follow_up_draft(conn, follow_up_id, "Hi Jordan, thanks for the chat…")
    assert followups.open_follow_up_draft(conn, follow_up_id) == "Hi Jordan, thanks for the chat…"


# --- page probe --------------------------------------------------------------


def _probe_path(tmp_path) -> str:
    probe = tmp_path / "probe_networking_tabs.py"
    probe.write_text(
        "import streamlit as st\n"
        "from careerpilot.pages.networking import render\n"
        "render()\n"
    )
    return str(probe)


def _seed_page_db(tmp_path):
    db_path = tmp_path / "net.db"
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        profile_id, job_id = _seed_profile_and_job(conn)
        application_id = repository.create_application(
            conn, profile_id=profile_id, job_id=job_id, status="interviewing"
        )
        jordan = repository.create_contact(
            conn,
            name="Jordan Lee",
            current_title="Data Lead",
            company="BluePeak Analytics",
            location="Denver, CO",
            shared_background=["Both studied at CU Boulder"],
            referral_status="offered",
        )
        repository.create_contact(conn, name="Morgan Chen", company="Skyline Health")
        repository.update_contact_outcome(conn, jordan, linked_application_id=application_id)
        repository.add_meeting(
            conn,
            contact_id=jordan,
            meeting_date="2026-11-10",
            meeting_type="coffee_chat",
            notes="Loved the conversation about the data team.",
        )
        repository.create_follow_up(
            conn, contact_id=jordan, due_date=(TODAY - timedelta(days=3)).isoformat()
        )
        repository.create_follow_up(
            conn, contact_id=jordan, due_date=(TODAY + timedelta(days=10)).isoformat()
        )
        return db_path, profile_id, jordan
    finally:
        conn.close()


def test_networking_page_tabs_filter_and_followup_queue(monkeypatch, tmp_path):
    db_path, profile_id, jordan_id = _seed_page_db(tmp_path)
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    at = AppTest.from_file(_probe_path(tmp_path), default_timeout=30)
    at.session_state["current_profile_id"] = profile_id
    at.run()
    assert not at.exception, at.exception

    # All three tabs exist with the right labels.
    tab_labels = {tab.label for tab in at.tabs}
    assert {"Contacts", "Contact details", "Follow-ups"} <= tab_labels

    body = lambda: " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "Jordan Lee" in body()
    assert "Morgan Chen" in body()

    # Detail tab: outcome form, log-meeting form, meeting timeline, scheduler.
    assert "Log a meeting" in body()
    assert "Meeting history" in body()
    assert "Loved the conversation about the data team." in body()
    button_labels = [str(b.label) for b in at.button]
    assert "Schedule follow-up" in button_labels
    assert "Log meeting" in button_labels
    assert "Save outcome" in button_labels

    # Follow-ups: overdue item highlighted via a warning.
    warnings = [str(el.value) for el in at.warning]
    assert any("OVERDUE" in w for w in warnings), warnings
    draft_buttons = [b for b in at.button if "draft_" in str(getattr(b, "key", ""))]
    assert draft_buttons, "Open draft button missing"
    draft_buttons[0].click().run()
    assert not at.exception, at.exception
    # T24 behavior: with a meeting logged but no LLM configured, "Open draft"
    # reports the unconfigured error instead of the old placeholder.
    assert any("not configured" in str(el.value) for el in at.error)

    # Search narrows the visible list (widget interactions last: tab panels
    # are only guaranteed fully rendered on the initial run).
    at.text_input(key="search_contacts").set_value("Jordan")
    at.run()
    assert not at.exception, at.exception
    assert "Jordan Lee" in body()
    assert "Morgan Chen" not in body()


def test_tracker_referral_badge_data_flow(conn_factory):
    """The Tracker's badge consumes repository.referral_statuses — same query."""
    conn = conn_factory()
    profile_id, job_id = _seed_profile_and_job(conn)
    application_id = repository.create_application(conn, profile_id=profile_id, job_id=job_id)
    contact_id = repository.create_contact(conn, name="Jordan Lee", company="BluePeak")
    repository.update_contact_outcome(
        conn, contact_id, referral_status="requested", linked_application_id=application_id
    )

    referrals = repository.referral_statuses(conn, profile_id=profile_id)
    assert referrals[job_id] == "requested"
