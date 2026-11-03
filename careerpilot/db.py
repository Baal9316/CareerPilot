"""SQLite schema and connection helpers for CareerPilot (stdlib sqlite3 only)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS profiles (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    name TEXT,
    email TEXT,
    desired_title TEXT,
    location TEXT,
    experience_level TEXT,
    work_arrangement TEXT CHECK (work_arrangement IN ('remote', 'hybrid', 'onsite', 'any')),
    updated_at TEXT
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


def get_connection(path: str | Path) -> sqlite3.Connection:
    """Open a SQLite connection at *path* with FK enforcement and Row rows.

    Creates the parent directory when it does not exist. Foreign keys are
    enabled per connection (SQLite default is off).
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db(path: str | Path) -> None:
    """Create all tables and indexes at *path* and stamp the schema version.

    Idempotent: safe to call repeatedly. Sets ``PRAGMA user_version`` to
    :data:`SCHEMA_VERSION` so future migrations can detect the schema age.
    """
    connection = get_connection(path)
    try:
        connection.executescript(SCHEMA_SQL)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        connection.commit()
    finally:
        connection.close()
