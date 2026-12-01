"""SQLite schema and connection helpers for CareerPilot (stdlib sqlite3 only)."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from careerpilot.config import load_settings

SCHEMA_VERSION = 5

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    name TEXT,
    email TEXT,
    desired_title TEXT,
    location TEXT,
    experience_level TEXT,
    work_arrangement TEXT CHECK (work_arrangement IN ('remote', 'hybrid', 'onsite', 'any')),
    updated_at TEXT,
    raw_resume_text TEXT,
    raw_linkedin_text TEXT,
    extracted_json TEXT,
    target_roles_json TEXT
);

CREATE TABLE IF NOT EXISTS resumes (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    filename TEXT,
    file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'docx')),
    raw_text TEXT,
    parsed_json TEXT,
    parser TEXT
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    source TEXT NOT NULL CHECK (source IN ('adzuna', 'sample')),
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT,
    location TEXT,
    description TEXT,
    salary_min REAL,
    salary_max REAL,
    url TEXT,
    posted_at TEXT,
    fetched_at TEXT,
    remote INTEGER NOT NULL DEFAULT 0 CHECK (remote IN (0, 1)),
    UNIQUE (source, external_id)
);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    resume_id INTEGER NOT NULL REFERENCES resumes(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    score INTEGER CHECK (score BETWEEN 0 AND 100),
    matched_skills_json TEXT,
    missing_skills_json TEXT,
    explanation TEXT,
    model TEXT,
    UNIQUE (resume_id, job_id)
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES jobs(id) ON DELETE CASCADE,
    status TEXT NOT NULL
        CHECK (status IN ('saved', 'applied', 'interviewing', 'offer', 'rejected', 'withdrawn'))
        DEFAULT 'saved',
    notes TEXT,
    applied_at TEXT,
    updated_at TEXT,
    UNIQUE (profile_id, job_id)
);

CREATE TABLE IF NOT EXISTS generated_documents (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    profile_id INTEGER NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
    job_id INTEGER REFERENCES jobs(id) ON DELETE SET NULL,
    kind TEXT NOT NULL CHECK (kind IN ('cover_letter', 'resume_suggestions')),
    content TEXT NOT NULL,
    model TEXT
);

-- Networking tables (tasks 21/22/23). The contacts table is schema v3;
-- schema v4 adds the outcome fields (referral status, next step, linked
-- application), the meeting log and the follow-up queue. Task 22 writes
-- contacts (import flow); tasks 23/25 read meetings/outcomes/follow-ups.
-- past_roles/education/shared_background are JSON columns populated by the
-- contact-import extraction.

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    name TEXT NOT NULL,
    headline TEXT,
    current_title TEXT,
    company TEXT,
    location TEXT,
    linkedin_url TEXT,
    past_roles_json TEXT,
    education_json TEXT,
    shared_background_json TEXT,
    source_text TEXT,
    referral_status TEXT DEFAULT 'none',
    next_step TEXT,
    linked_application_id INTEGER REFERENCES applications(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_contacts_company ON contacts(company);
CREATE INDEX IF NOT EXISTS ix_contacts_name ON contacts(name);

CREATE TABLE IF NOT EXISTS meetings (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    meeting_date TEXT NOT NULL,
    meeting_type TEXT NOT NULL
        CHECK (meeting_type IN ('coffee_chat', 'informational_interview', 'event', 'other')),
    notes TEXT,
    summary TEXT,
    outcome TEXT,
    action_items_json TEXT
);

CREATE TABLE IF NOT EXISTS follow_ups (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,
    due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open'
        CHECK (status IN ('open', 'sent', 'skipped')),
    draft TEXT,
    draft_subject TEXT,
    draft_body TEXT
);

CREATE INDEX IF NOT EXISTS ix_meetings_contact_id ON meetings(contact_id);
CREATE INDEX IF NOT EXISTS ix_follow_ups_contact_id ON follow_ups(contact_id);
CREATE INDEX IF NOT EXISTS ix_follow_ups_due_date ON follow_ups(due_date);

-- Foreign-key indexes.
CREATE INDEX IF NOT EXISTS ix_resumes_profile_id ON resumes(profile_id);
CREATE INDEX IF NOT EXISTS ix_matches_resume_id ON matches(resume_id);
CREATE INDEX IF NOT EXISTS ix_matches_job_id ON matches(job_id);
CREATE INDEX IF NOT EXISTS ix_applications_profile_id ON applications(profile_id);
CREATE INDEX IF NOT EXISTS ix_applications_job_id ON applications(job_id);
CREATE INDEX IF NOT EXISTS ix_generated_documents_profile_id ON generated_documents(profile_id);
CREATE INDEX IF NOT EXISTS ix_generated_documents_job_id ON generated_documents(job_id);

-- Common query filter.
CREATE INDEX IF NOT EXISTS ix_applications_status ON applications(status);
"""

#: Statements that upgrade an existing database to each version. A fresh
#: database gets the full SCHEMA_SQL instead and skips these.
MIGRATIONS: dict[int, tuple[str, ...]] = {
    2: (
        "ALTER TABLE profiles ADD COLUMN raw_resume_text TEXT",
        "ALTER TABLE profiles ADD COLUMN raw_linkedin_text TEXT",
        "ALTER TABLE profiles ADD COLUMN extracted_json TEXT",
        "ALTER TABLE profiles ADD COLUMN target_roles_json TEXT",
        "ALTER TABLE jobs ADD COLUMN remote INTEGER NOT NULL DEFAULT 0 CHECK (remote IN (0, 1))",
    ),
    3: (
        "CREATE TABLE IF NOT EXISTS contacts ("
        " id INTEGER PRIMARY KEY,"
        " created_at TEXT DEFAULT CURRENT_TIMESTAMP,"
        " name TEXT NOT NULL,"
        " headline TEXT,"
        " current_title TEXT,"
        " company TEXT,"
        " location TEXT,"
        " linkedin_url TEXT,"
        " past_roles_json TEXT,"
        " education_json TEXT,"
        " shared_background_json TEXT,"
        " source_text TEXT"
        ")",
        "CREATE INDEX IF NOT EXISTS ix_contacts_company ON contacts(company)",
        "CREATE INDEX IF NOT EXISTS ix_contacts_name ON contacts(name)",
    ),
    4: (
        "ALTER TABLE contacts ADD COLUMN referral_status TEXT DEFAULT 'none'",
        "ALTER TABLE contacts ADD COLUMN next_step TEXT",
        "ALTER TABLE contacts ADD COLUMN linked_application_id INTEGER "
        "REFERENCES applications(id) ON DELETE SET NULL",
        "CREATE TABLE IF NOT EXISTS meetings ("
        " id INTEGER PRIMARY KEY,"
        " created_at TEXT DEFAULT CURRENT_TIMESTAMP,"
        " contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,"
        " meeting_date TEXT NOT NULL,"
        " meeting_type TEXT NOT NULL"
        " CHECK (meeting_type IN ('coffee_chat', 'informational_interview', 'event', 'other')),"
        " notes TEXT,"
        " summary TEXT,"
        " outcome TEXT)",
        "CREATE TABLE IF NOT EXISTS follow_ups ("
        " id INTEGER PRIMARY KEY,"
        " created_at TEXT DEFAULT CURRENT_TIMESTAMP,"
        " contact_id INTEGER NOT NULL REFERENCES contacts(id) ON DELETE CASCADE,"
        " due_date TEXT NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'open'"
        " CHECK (status IN ('open', 'sent', 'skipped')),"
        " draft TEXT)",
        "CREATE INDEX IF NOT EXISTS ix_meetings_contact_id ON meetings(contact_id)",
        "CREATE INDEX IF NOT EXISTS ix_follow_ups_contact_id ON follow_ups(contact_id)",
        "CREATE INDEX IF NOT EXISTS ix_follow_ups_due_date ON follow_ups(due_date)",
    ),
    5: (
        "ALTER TABLE meetings ADD COLUMN action_items_json TEXT",
        "ALTER TABLE follow_ups ADD COLUMN draft_subject TEXT",
        "ALTER TABLE follow_ups ADD COLUMN draft_body TEXT",
    ),
}


def default_db_path() -> Path:
    """Database path from the ``DATABASE_PATH`` setting (default ``data/careerpilot.db``)."""
    return Path(load_settings().database_path)


def get_connection(path: str | Path | None = None) -> sqlite3.Connection:
    """Open a SQLite connection at *path* with FK enforcement and Row rows.

    *path* defaults to :func:`default_db_path`. Creates the parent directory
    when it does not exist. Foreign keys are enabled per connection (SQLite
    default is off).
    """
    path = Path(path) if path is not None else default_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def _migration_column_exists(connection: sqlite3.Connection, statement: str) -> bool:
    """True when an ALTER ADD COLUMN migration targets an existing column.

    Fresh databases get the full SCHEMA_SQL (including the new columns), so
    replaying ALTERs from the migration list would fail with "duplicate
    column name". Column existence is checked via PRAGMA table_info.
    """
    match = re.match(r"^ALTER TABLE (\w+) ADD COLUMN (\w+)", statement.strip())
    if not match:
        return False
    table, column = match.groups()
    try:
        columns = {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}
    except sqlite3.OperationalError:
        return False
    return column in columns


def get_schema_version(connection: sqlite3.Connection) -> int:
    """Return the schema version of an open database (0 for an empty one).

    Reads the ``schema_version`` table when present, otherwise falls back to
    ``PRAGMA user_version`` (databases created before the table existed).
    """
    has_table = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_version'"
    ).fetchone()
    if has_table:
        row = connection.execute("SELECT MAX(version) FROM schema_version").fetchone()
        if row[0] is not None:
            return int(row[0])
    return int(connection.execute("PRAGMA user_version").fetchone()[0])


def init_db(path: str | Path | None = None) -> Path:
    """Create missing tables and indexes at *path* and record the schema version.

    *path* defaults to :func:`default_db_path`. Idempotent: safe to call on
    every app start. An older database is upgraded with :data:`MIGRATIONS`.
    The version is recorded in the ``schema_version`` table and mirrored in
    ``PRAGMA user_version``. Returns the database path.
    """
    path = Path(path) if path is not None else default_db_path()
    connection = get_connection(path)
    try:
        current = get_schema_version(connection)
        if current > SCHEMA_VERSION:
            raise RuntimeError(
                f"Database {path} is at schema version {current}, newer than "
                f"this code ({SCHEMA_VERSION}). Update CareerPilot."
            )
        is_fresh = current == 0
        connection.executescript(SCHEMA_SQL)
        if not is_fresh:
            for version in range(current + 1, SCHEMA_VERSION + 1):
                for statement in MIGRATIONS.get(version, ()):
                    if _migration_column_exists(connection, statement):
                        continue
                    connection.execute(statement)
        connection.execute(
            "INSERT OR IGNORE INTO schema_version (version) VALUES (?)", (SCHEMA_VERSION,)
        )
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.commit()
    finally:
        connection.close()
    return path
