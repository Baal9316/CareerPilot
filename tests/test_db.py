"""Tests for careerpilot.db — tmp_path databases, no network."""

import sqlite3

import pytest

from careerpilot.db import SCHEMA_VERSION, get_connection, init_db

TABLES = {"profiles", "resumes", "jobs", "matches", "applications", "generated_documents"}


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
    profile_id = _insert(conn, "INSERT INTO profiles (name) VALUES ('Ada Lovelace')")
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


def test_tables_exist(connection):
    found = {
        row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert TABLES <= found


def test_user_version_stamped(connection):
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    assert version == SCHEMA_VERSION == 1


def test_init_db_is_idempotent(tmp_path):
    path = tmp_path / "test.db"
    init_db(path)
    init_db(path)  # second run must not raise and must leave tables intact
    conn = get_connection(path)
    try:
        found = {
            row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    finally:
        conn.close()
    assert TABLES <= found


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
