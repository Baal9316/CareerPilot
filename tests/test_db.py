"""Tests for careerpilot.db — tmp_path databases, no network."""

import sqlite3

import pytest

from careerpilot.db import (
    SCHEMA_VERSION,
    default_db_path,
    get_connection,
    get_schema_version,
    init_db,
)

TABLES = {
    "schema_version",
    "profiles",
    "resumes",
    "jobs",
    "matches",
    "applications",
    "generated_documents",
}

# The v1 tables exactly as PR #24 first created them, for the migration test.
_V1_PROFILES_AND_JOBS = """
CREATE TABLE profiles (
    id INTEGER PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP, name TEXT, email TEXT,
    desired_title TEXT, location TEXT, experience_level TEXT, work_arrangement TEXT, updated_at TEXT
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP, source TEXT NOT NULL,
    external_id TEXT NOT NULL, title TEXT NOT NULL, company TEXT, location TEXT, description TEXT,
    salary_min REAL, salary_max REAL, url TEXT, posted_at TEXT, fetched_at TEXT,
    UNIQUE (source, external_id)
);
INSERT INTO jobs (source, external_id, title) VALUES ('sample', 'old-1', 'Old Job');
PRAGMA user_version = 1;
"""


@pytest.fixture
def connection(tmp_path):
    """An initialized, FK-enforcing connection to a fresh tmp database."""
    path = tmp_path / "test.db"
    init_db(path)
    conn = get_connection(path)
    yield conn
    conn.close()


def _insert(conn, sql, params=()):
    cursor = conn.execute(sql, params)
    conn.commit()
    return cursor.lastrowid


def _seed(conn):
    """Insert one valid profile and one valid job; return both ids."""
    profile_id = _insert(conn, "INSERT INTO profiles (name) VALUES ('Test Candidate')")
    job_id = _insert(
        conn,
        "INSERT INTO jobs (source, external_id, title) VALUES ('sample', 'ext-1', 'Test Engineer')",
    )
    return profile_id, job_id


def _seed_resume(conn, profile_id):
    return _insert(
        conn,
        "INSERT INTO resumes (profile_id, filename, file_type) VALUES (?, 'cv.pdf', 'pdf')",
        (profile_id,),
    )


def _columns(conn, table):
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def test_tables_exist(connection):
    found = {
        row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert TABLES <= found


def test_spec_columns_exist(connection):
    assert {"raw_resume_text", "raw_linkedin_text", "extracted_json", "target_roles_json", "created_at"} <= _columns(
        connection, "profiles"
    )
    assert {"source", "external_id", "title", "company", "location", "remote", "description", "posted_at"} <= _columns(
        connection, "jobs"
    )
    assert {"job_id", "status", "notes", "applied_at", "updated_at"} <= _columns(connection, "applications")


def test_schema_version_recorded(connection):
    assert get_schema_version(connection) == SCHEMA_VERSION
    rows = connection.execute("SELECT version FROM schema_version").fetchall()
    assert [row["version"] for row in rows] == [SCHEMA_VERSION]
    assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


def test_init_db_is_idempotent(tmp_path):
    path = tmp_path / "test.db"
    init_db(path)
    init_db(path)  # second run must not raise and must leave tables intact
    conn = get_connection(path)
    try:
        found = {
            row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        versions = conn.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0]
    finally:
        conn.close()
    assert TABLES <= found
    assert versions == 1


def test_init_db_upgrades_a_v1_database(tmp_path):
    path = tmp_path / "v1.db"
    raw = sqlite3.connect(path)
    raw.executescript(_V1_PROFILES_AND_JOBS)
    raw.close()

    init_db(path)

    conn = get_connection(path)
    try:
        assert get_schema_version(conn) == SCHEMA_VERSION
        assert {"raw_resume_text", "target_roles_json"} <= _columns(conn, "profiles")
        old_job = conn.execute("SELECT title, remote FROM jobs WHERE external_id = 'old-1'").fetchone()
    finally:
        conn.close()
    assert old_job["title"] == "Old Job"  # existing data survives the upgrade
    assert old_job["remote"] == 0


def test_init_db_refuses_a_newer_database(tmp_path):
    path = tmp_path / "future.db"
    init_db(path)
    conn = get_connection(path)
    conn.execute("INSERT INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION + 1,))
    conn.commit()
    conn.close()
    with pytest.raises(RuntimeError, match="newer"):
        init_db(path)


def test_db_path_comes_from_environment(monkeypatch, tmp_path):
    target = tmp_path / "nested" / "from-env.db"
    monkeypatch.setenv("DATABASE_PATH", str(target))
    assert default_db_path() == target
    assert init_db() == target
    assert target.exists()


def test_db_path_default(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_PATH", raising=False)  # conftest defaults it to a tmp db
    monkeypatch.chdir(tmp_path)  # no .env here, so the built-in default applies
    assert str(default_db_path()) == "data/careerpilot.db"


def test_foreign_keys_enforced(connection):
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO resumes (profile_id, filename, file_type) VALUES (999, 'cv.pdf', 'pdf')"
        )


def test_check_rejects_bad_file_type(connection):
    profile_id, _ = _seed(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO resumes (profile_id, filename, file_type) VALUES (?, 'cv.txt', 'txt')",
            (profile_id,),
        )


def test_check_rejects_bad_status(connection):
    profile_id, job_id = _seed(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO applications (profile_id, job_id, status) VALUES (?, ?, 'bogus')",
            (profile_id, job_id),
        )


def test_check_rejects_bad_remote_flag(connection):
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO jobs (source, external_id, title, remote) VALUES ('sample', 'r-1', 'Job', 2)"
        )


def test_check_rejects_bad_score(connection):
    profile_id, job_id = _seed(connection)
    resume_id = _seed_resume(connection, profile_id)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO matches (resume_id, job_id, score) VALUES (?, ?, 150)",
            (resume_id, job_id),
        )


def test_jobs_unique_per_source_and_external_id(connection):
    _insert(
        connection,
        "INSERT INTO jobs (source, external_id, title) VALUES ('sample', 'dup-1', 'Job A')",
    )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO jobs (source, external_id, title) VALUES ('sample', 'dup-1', 'Job B')"
        )


def test_matches_unique_per_resume_job_pair(connection):
    profile_id, job_id = _seed(connection)
    resume_id = _seed_resume(connection, profile_id)
    _insert(
        connection,
        "INSERT INTO matches (resume_id, job_id, score) VALUES (?, ?, 80)",
        (resume_id, job_id),
    )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO matches (resume_id, job_id, score) VALUES (?, ?, 90)",
            (resume_id, job_id),
        )


def test_applications_unique_per_profile_job_pair(connection):
    profile_id, job_id = _seed(connection)
    _insert(
        connection,
        "INSERT INTO applications (profile_id, job_id) VALUES (?, ?)",
        (profile_id, job_id),
    )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO applications (profile_id, job_id, status) VALUES (?, ?, 'applied')",
            (profile_id, job_id),
        )


def test_jobs_null_external_id_rejected(connection):
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO jobs (source, external_id, title) VALUES ('sample', NULL, 'Job X')"
        )


def test_applications_null_status_rejected(connection):
    profile_id, job_id = _seed(connection)
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO applications (profile_id, job_id, status) VALUES (?, ?, NULL)",
            (profile_id, job_id),
        )


def test_deleting_profile_cascades_to_resumes_and_applications(connection):
    profile_id, job_id = _seed(connection)
    _seed_resume(connection, profile_id)
    _insert(
        connection,
        "INSERT INTO applications (profile_id, job_id) VALUES (?, ?)",
        (profile_id, job_id),
    )
    connection.execute("DELETE FROM profiles WHERE id = ?", (profile_id,))
    connection.commit()
    assert connection.execute("SELECT COUNT(*) FROM resumes").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM applications").fetchone()[0] == 0


def test_deleting_job_sets_generated_document_job_to_null(connection):
    profile_id, job_id = _seed(connection)
    document_id = _insert(
        connection,
        "INSERT INTO generated_documents (profile_id, job_id, kind, content) "
        "VALUES (?, ?, 'cover_letter', 'Dear Hiring Team')",
        (profile_id, job_id),
    )
    connection.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
    connection.commit()
    row = connection.execute(
        "SELECT job_id FROM generated_documents WHERE id = ?", (document_id,)
    ).fetchone()
    assert row["job_id"] is None
