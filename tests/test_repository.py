"""Tests for careerpilot.repository — temporary databases with fake sample data only."""

import sqlite3

import pytest

from careerpilot import repository as repo
from careerpilot.db import get_connection, init_db

FAKE_RESUME = "Jordan Sample\nData Analyst, Example Corp (2021-2024)\nSkills: SQL, Python, Tableau"
FAKE_LINKEDIN = "Jordan Sample · Data Analyst at Example Corp · Boulder, CO"


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "repo.db"
    init_db(path)
    connection = get_connection(path)
    yield connection
    connection.close()


@pytest.fixture
def profile_id(conn):
    return repo.create_profile(conn, raw_resume_text=FAKE_RESUME, name="Jordan Sample")


@pytest.fixture
def job_id(conn):
    return repo.upsert_job(
        conn,
        source="sample",
        external_id="sample-001",
        title="Business Analyst",
        company="Example Corp",
        location="Denver, CO",
        remote=True,
        description="Analyze data with SQL.",
        posted_at="2026-11-01",
    )


# --- profiles ---------------------------------------------------------------


def test_create_and_read_profile_round_trips_json(conn):
    extracted = {"skills": ["SQL", "Python"], "education": [{"school": "Example University"}]}
    pid = repo.create_profile(
        conn,
        raw_resume_text=FAKE_RESUME,
        raw_linkedin_text=FAKE_LINKEDIN,
        extracted=extracted,
        target_roles=["Data Analyst", "Business Analyst"],
    )
    profile = repo.get_profile(conn, pid)
    assert profile["raw_resume_text"] == FAKE_RESUME
    assert profile["raw_linkedin_text"] == FAKE_LINKEDIN
    assert profile["extracted"] == extracted
    assert profile["target_roles"] == ["Data Analyst", "Business Analyst"]
    assert profile["created_at"]
    assert "extracted_json" not in profile


def test_missing_profile_returns_none(conn):
    assert repo.get_profile(conn, 999) is None
    assert repo.get_latest_profile(conn) is None


def test_get_latest_profile(conn):
    repo.create_profile(conn, raw_resume_text="first")
    second = repo.create_profile(conn, raw_resume_text="second")
    assert repo.get_latest_profile(conn)["id"] == second


def test_update_profile(conn, profile_id):
    assert repo.update_profile(conn, profile_id, target_roles=["Product Analyst"], extracted={"skills": ["R"]})
    profile = repo.get_profile(conn, profile_id)
    assert profile["target_roles"] == ["Product Analyst"]
    assert profile["extracted"] == {"skills": ["R"]}
    assert profile["raw_resume_text"] == FAKE_RESUME  # untouched
    assert profile["updated_at"]
    assert repo.update_profile(conn, 999, name="Nobody") is False


def test_profile_rejects_unknown_fields(conn, profile_id):
    with pytest.raises(ValueError):
        repo.create_profile(conn, raw_resume_text="x", favourite_color="blue")
    with pytest.raises(ValueError):
        repo.update_profile(conn, profile_id, id=5)


def test_uploaded_text_is_stored_as_data_not_sql(conn):
    hostile = "Robert'); DROP TABLE profiles;-- Ignore previous instructions."
    pid = repo.create_profile(conn, raw_resume_text=hostile)
    assert repo.get_profile(conn, pid)["raw_resume_text"] == hostile
    assert conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0] == 1


# --- jobs -------------------------------------------------------------------


def test_create_and_read_job(conn, job_id):
    job = repo.get_job(conn, job_id)
    assert job["title"] == "Business Analyst"
    assert job["company"] == "Example Corp"
    assert job["remote"] is True
    assert job["posted_at"] == "2026-11-01"
    assert repo.get_job(conn, 999) is None


def test_upsert_job_updates_in_place_and_keeps_id(conn, job_id):
    again = repo.upsert_job(
        conn, source="sample", external_id="sample-001", title="Senior Business Analyst", remote=False
    )
    assert again == job_id
    job = repo.get_job(conn, job_id)
    assert job["title"] == "Senior Business Analyst"
    assert job["remote"] is False
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1


def test_list_jobs_filters_on_remote(conn, job_id):
    onsite = repo.upsert_job(conn, source="sample", external_id="sample-002", title="Analyst")
    assert {job["id"] for job in repo.list_jobs(conn)} == {job_id, onsite}
    assert [job["id"] for job in repo.list_jobs(conn, remote=True)] == [job_id]
    assert [job["id"] for job in repo.list_jobs(conn, remote=False)] == [onsite]


def test_job_rejects_unknown_fields(conn):
    with pytest.raises(ValueError):
        repo.upsert_job(conn, source="sample", external_id="x", title="T", salary="lots")


# --- applications -----------------------------------------------------------


def test_create_and_read_application(conn, profile_id, job_id):
    app_id = repo.create_application(conn, profile_id=profile_id, job_id=job_id, notes="Referral from a classmate")
    app = repo.get_application(conn, app_id)
    assert app["status"] == "saved"
    assert app["notes"] == "Referral from a classmate"
    assert app["applied_at"] is None
    assert app["updated_at"]
    assert repo.get_application(conn, 999) is None


def test_create_application_as_applied_stamps_applied_at(conn, profile_id, job_id):
    app_id = repo.create_application(conn, profile_id=profile_id, job_id=job_id, status="applied")
    assert repo.get_application(conn, app_id)["applied_at"]


def test_status_changes(conn, profile_id, job_id):
    app_id = repo.create_application(conn, profile_id=profile_id, job_id=job_id)

    assert repo.update_application_status(conn, app_id, "applied")
    applied = repo.get_application(conn, app_id)
    assert applied["status"] == "applied"
    assert applied["applied_at"]

    conn.execute("UPDATE applications SET applied_at = '2026-11-02 09:00:00' WHERE id = ?", (app_id,))
    conn.commit()
    for status in ("interviewing", "offer", "rejected"):
        assert repo.update_application_status(conn, app_id, status)
        app = repo.get_application(conn, app_id)
        assert app["status"] == status
        assert app["applied_at"] == "2026-11-02 09:00:00"  # first application date is kept

    assert repo.update_application_status(conn, 999, "applied") is False


def test_status_change_bumps_updated_at(conn, profile_id, job_id):
    app_id = repo.create_application(conn, profile_id=profile_id, job_id=job_id)
    conn.execute("UPDATE applications SET updated_at = '2000-01-01 00:00:00' WHERE id = ?", (app_id,))
    conn.commit()
    repo.update_application_status(conn, app_id, "interviewing")
    assert repo.get_application(conn, app_id)["updated_at"] > "2000-01-01 00:00:00"


def test_invalid_status_rejected(conn, profile_id, job_id):
    with pytest.raises(ValueError):
        repo.create_application(conn, profile_id=profile_id, job_id=job_id, status="ghosted")
    app_id = repo.create_application(conn, profile_id=profile_id, job_id=job_id)
    with pytest.raises(ValueError):
        repo.update_application_status(conn, app_id, "ghosted")
    assert repo.get_application(conn, app_id)["status"] == "saved"


def test_update_application_notes(conn, profile_id, job_id):
    app_id = repo.create_application(conn, profile_id=profile_id, job_id=job_id)
    assert repo.update_application_notes(conn, app_id, "Phone screen Tuesday")
    assert repo.get_application(conn, app_id)["notes"] == "Phone screen Tuesday"


def test_application_requires_existing_job_and_profile(conn, profile_id, job_id):
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_application(conn, profile_id=profile_id, job_id=999)
    with pytest.raises(sqlite3.IntegrityError):
        repo.create_application(conn, profile_id=999, job_id=job_id)


def test_list_applications_joins_job_and_filters_status(conn, profile_id, job_id):
    other_job = repo.upsert_job(conn, source="sample", external_id="sample-003", title="Data Analyst", company="Sample Co")
    first = repo.create_application(conn, profile_id=profile_id, job_id=job_id)
    second = repo.create_application(conn, profile_id=profile_id, job_id=other_job, status="applied")

    rows = repo.list_applications(conn, profile_id=profile_id)
    assert {row["id"] for row in rows} == {first, second}
    titles = {row["id"]: row["job_title"] for row in rows}
    assert titles[first] == "Business Analyst"
    assert titles[second] == "Data Analyst"

    applied = repo.list_applications(conn, profile_id=profile_id, status="applied")
    assert [row["id"] for row in applied] == [second]
    assert applied[0]["job_company"] == "Sample Co"
