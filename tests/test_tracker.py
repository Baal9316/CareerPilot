"""Tracker: status-change logic, repository helpers and the page (fake data, tmp databases)."""

from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from careerpilot import repository as repo
from careerpilot.db import get_connection, init_db
from careerpilot.pages import tracker


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "tracker.db"
    monkeypatch.setenv("DATABASE_PATH", str(path))
    init_db(path)
    return path


@pytest.fixture
def conn(db_path):
    connection = get_connection(db_path)
    yield connection
    connection.close()


def _seed(conn, statuses=("saved",)):
    """One fake profile plus one tracked sample job per status; returns (profile_id, app_ids)."""
    profile_id = repo.create_profile(conn, raw_resume_text="Jordan Sample — fake resume", name="Jordan Sample")
    app_ids = []
    for index, status in enumerate(statuses):
        job_id = repo.upsert_job(
            conn,
            source="sample",
            external_id=f"sample-{index:03d}",
            title=f"Analyst {index}",
            company="Example Corp",
        )
        app_ids.append(repo.create_application(conn, profile_id=profile_id, job_id=job_id, status=status))
    return profile_id, app_ids


# --- repository helpers ---------------------------------------------------------


def test_counts_include_every_status(conn):
    profile_id, _ = _seed(conn, ("saved", "saved", "applied", "offer"))
    counts = repo.count_applications_by_status(conn, profile_id=profile_id)
    assert counts == {"saved": 2, "applied": 1, "interviewing": 0, "offer": 1, "rejected": 0, "withdrawn": 0}


def test_counts_are_per_profile(conn):
    profile_id, _ = _seed(conn, ("saved",))
    other = repo.create_profile(conn, raw_resume_text="someone else")
    assert sum(repo.count_applications_by_status(conn, profile_id=other).values()) == 0
    assert repo.count_applications_by_status(conn, profile_id=profile_id)["saved"] == 1


def test_set_and_clear_applied_date(conn):
    _, (app_id,) = _seed(conn)
    assert repo.update_application_applied_at(conn, app_id, date(2026, 11, 3))
    assert repo.get_application(conn, app_id)["applied_at"] == "2026-11-03"
    assert repo.update_application_applied_at(conn, app_id, None)
    assert repo.get_application(conn, app_id)["applied_at"] is None
    assert repo.update_application_applied_at(conn, 999, None) is False


def test_delete_application_keeps_the_job(conn):
    _, (app_id,) = _seed(conn)
    job_id = repo.get_application(conn, app_id)["job_id"]
    assert repo.delete_application(conn, app_id)
    assert repo.get_application(conn, app_id) is None
    assert repo.get_job(conn, job_id) is not None
    assert repo.delete_application(conn, app_id) is False


def test_referral_placeholder_is_empty_until_task_21(conn):
    profile_id, _ = _seed(conn)
    assert repo.referral_statuses(conn, profile_id=profile_id) == {}


# --- status-change logic (save_changes) ------------------------------------------


def test_status_change_only(conn):
    _, (app_id,) = _seed(conn, ("applied",))
    app = repo.get_application(conn, app_id)
    changed = tracker.save_changes(
        conn, app, status="interviewing", applied_on=tracker.parse_applied_date(app["applied_at"]), notes=None
    )
    assert changed == ["status"]
    after = repo.get_application(conn, app_id)
    assert after["status"] == "interviewing"
    assert after["applied_at"] == app["applied_at"]  # applied date untouched


def test_first_move_to_applied_stamps_today(conn):
    _, (app_id,) = _seed(conn)
    app = repo.get_application(conn, app_id)
    assert tracker.save_changes(conn, app, status="applied", applied_on=None, notes="") == ["status"]
    after = repo.get_application(conn, app_id)
    assert after["status"] == "applied"
    assert after["applied_at"]  # auto-stamped by the status change


def test_typed_applied_date_wins_over_auto_stamp(conn):
    _, (app_id,) = _seed(conn)
    app = repo.get_application(conn, app_id)
    changed = tracker.save_changes(conn, app, status="applied", applied_on=date(2026, 10, 30), notes="")
    assert changed == ["status", "applied date"]
    assert repo.get_application(conn, app_id)["applied_at"] == "2026-10-30"


def test_moving_past_applied_keeps_the_applied_date(conn):
    _, (app_id,) = _seed(conn)
    repo.update_application_applied_at(conn, app_id, date(2026, 11, 1))
    for status in ("interviewing", "offer", "rejected", "withdrawn", "saved"):
        app = repo.get_application(conn, app_id)
        tracker.save_changes(conn, app, status=status, applied_on=date(2026, 11, 1), notes=None)
        after = repo.get_application(conn, app_id)
        assert after["status"] == status
        assert after["applied_at"] == "2026-11-01"


def test_notes_are_trimmed_and_blank_means_none(conn):
    _, (app_id,) = _seed(conn)
    app = repo.get_application(conn, app_id)
    assert tracker.save_changes(conn, app, status="saved", applied_on=None, notes="  Call recruiter Friday  ") == ["notes"]
    app = repo.get_application(conn, app_id)
    assert app["notes"] == "Call recruiter Friday"
    assert tracker.save_changes(conn, app, status="saved", applied_on=None, notes="   ") == ["notes"]
    assert repo.get_application(conn, app_id)["notes"] is None


def test_no_edits_changes_nothing(conn):
    _, (app_id,) = _seed(conn)
    app = repo.get_application(conn, app_id)
    assert tracker.save_changes(conn, app, status="saved", applied_on=None, notes="") == []
    assert repo.get_application(conn, app_id)["updated_at"] == app["updated_at"]


def test_invalid_status_is_rejected(conn):
    _, (app_id,) = _seed(conn)
    app = repo.get_application(conn, app_id)
    with pytest.raises(ValueError):
        tracker.save_changes(conn, app, status="ghosted", applied_on=None, notes=None)
    assert repo.get_application(conn, app_id)["status"] == "saved"


# --- pure helpers ----------------------------------------------------------------


def test_parse_applied_date():
    assert tracker.parse_applied_date(None) is None
    assert tracker.parse_applied_date("") is None
    assert tracker.parse_applied_date("2026-11-03") == date(2026, 11, 3)
    assert tracker.parse_applied_date("2026-11-03 14:05:00") == date(2026, 11, 3)
    assert tracker.parse_applied_date("not a date") is None


def test_group_by_status_orders_and_filters():
    apps = [{"id": 1, "status": "offer"}, {"id": 2, "status": "saved"}, {"id": 3, "status": "saved"}]
    groups = tracker.group_by_status(apps)
    assert [status for status, _ in groups] == ["saved", "offer"]  # pipeline order, empty groups skipped
    assert [a["id"] for a in groups[0][1]] == [2, 3]
    assert tracker.group_by_status(apps, "interviewing") == [("interviewing", [])]
    assert [a["id"] for a in tracker.group_by_status(apps, "offer")[0][1]] == [1]


# --- page ------------------------------------------------------------------------


def _tracker_script():
    from careerpilot.pages import tracker

    tracker.render()


def _run(profile_id=None):
    at = AppTest.from_function(_tracker_script, default_timeout=30)
    if profile_id is not None:
        at.session_state["current_profile_id"] = profile_id
    at.run()
    assert not at.exception
    return at


def _main_text(at):
    return " ".join(str(getattr(el, "value", "")) for el in at.main)


def test_page_without_profile_asks_for_one(db_path):
    at = _run()
    assert tracker.NO_PROFILE in _main_text(at)


def test_page_empty_state(conn):
    profile_id = repo.create_profile(conn, raw_resume_text="fake")
    at = _run(profile_id)
    assert tracker.EMPTY_STATE in _main_text(at)
    assert [m.value for m in at.metric] == ["0"] * len(repo.APPLICATION_STATUSES)


def test_page_shows_counts_and_groups(conn):
    profile_id, _ = _seed(conn, ("saved", "saved", "interviewing"))
    at = _run(profile_id)
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Saved"] == "2"
    assert metrics["Interviewing"] == "1"
    assert metrics["Offer"] == "0"
    assert [h.value for h in at.subheader] == ["Saved (2)", "Interviewing (1)"]
    assert "Referral" not in _main_text(at)  # no badge until task 21 provides data


def test_page_filter_to_one_status(conn):
    profile_id, _ = _seed(conn, ("saved", "offer"))
    at = _run(profile_id)
    at.selectbox(key="tracker_status_filter").select("offer").run()
    assert not at.exception
    assert [h.value for h in at.subheader] == ["Offer (1)"]


def test_page_changes_status_and_notes(conn):
    profile_id, (app_id,) = _seed(conn)
    at = _run(profile_id)
    at.selectbox(key=f"status_{app_id}").select("applied")
    at.text_area(key=f"notes_{app_id}").input("Applied through the careers site")
    at.button(key=f"FormSubmitter:application_{app_id}-Save changes").click().run()
    assert not at.exception
    saved = repo.get_application(conn, app_id)
    assert saved["status"] == "applied"
    assert saved["applied_at"]
    assert saved["notes"] == "Applied through the careers site"
    assert {m.label: m.value for m in at.metric}["Applied"] == "1"


def test_page_remove_needs_confirmation(conn):
    profile_id, (app_id,) = _seed(conn)
    at = _run(profile_id)
    at.button(key=f"remove_{app_id}").click().run()
    assert repo.get_application(conn, app_id) is not None  # first click only asks
    at.button(key=f"cancel_remove_{app_id}").click().run()
    assert repo.get_application(conn, app_id) is not None
    at.button(key=f"remove_{app_id}").click().run()
    at.button(key=f"confirm_remove_{app_id}").click().run()
    assert not at.exception
    assert repo.get_application(conn, app_id) is None
    assert tracker.EMPTY_STATE in _main_text(at)
