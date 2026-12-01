"""Data-access helpers for profiles, jobs and applications.

Every function takes an open connection from :func:`careerpilot.db.get_connection`
and returns plain ``dict`` rows (JSON columns already decoded), so pages never
write SQL. All values are bound as query parameters, never formatted into SQL.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from typing import Any

APPLICATION_STATUSES = ("saved", "applied", "interviewing", "offer", "rejected", "withdrawn")

_PROFILE_JSON_FIELDS = {"extracted": "extracted_json", "target_roles": "target_roles_json"}
_PROFILE_TEXT_FIELDS = (
    "name",
    "email",
    "desired_title",
    "location",
    "experience_level",
    "work_arrangement",
    "raw_resume_text",
    "raw_linkedin_text",
)
_JOB_FIELDS = (
    "company",
    "location",
    "description",
    "salary_min",
    "salary_max",
    "url",
    "posted_at",
    "fetched_at",
)


def _profile_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Turn a profiles row into a dict with ``extracted`` / ``target_roles`` decoded."""
    if row is None:
        return None
    data = dict(row)
    for key, column in _PROFILE_JSON_FIELDS.items():
        raw = data.pop(column)
        data[key] = json.loads(raw) if raw else None
    return data


def _job_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Turn a jobs row into a dict with ``remote`` as a bool."""
    if row is None:
        return None
    data = dict(row)
    data["remote"] = bool(data["remote"])
    return data


def _check_status(status: str) -> None:
    if status not in APPLICATION_STATUSES:
        raise ValueError(f"Unknown status {status!r}; expected one of {APPLICATION_STATUSES}")


# --- profiles ---------------------------------------------------------------


def create_profile(
    conn: sqlite3.Connection,
    *,
    raw_resume_text: str | None = None,
    raw_linkedin_text: str | None = None,
    extracted: dict | None = None,
    target_roles: list[str] | list[dict] | None = None,
    **fields: Any,
) -> int:
    """Insert a profile and return its id.

    ``extracted`` and ``target_roles`` are stored as JSON. ``target_roles``
    is either the raw titles (list of str) or the confirmed role dicts from
    the profile task (``{title, seniority, industries, evidence}``). Other
    keyword arguments must be profile columns (``name``, ``email``, ...).
    """
    unknown = set(fields) - set(_PROFILE_TEXT_FIELDS)
    if unknown:
        raise ValueError(f"Unknown profile fields: {sorted(unknown)}")
    values: dict[str, Any] = {
        **fields,
        "raw_resume_text": raw_resume_text,
        "raw_linkedin_text": raw_linkedin_text,
        "extracted_json": json.dumps(extracted) if extracted is not None else None,
        "target_roles_json": json.dumps(target_roles) if target_roles is not None else None,
    }
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    cursor = conn.execute(
        f"INSERT INTO profiles ({columns}) VALUES ({placeholders})", tuple(values.values())
    )
    conn.commit()
    return int(cursor.lastrowid)


def get_profile(conn: sqlite3.Connection, profile_id: int) -> dict[str, Any] | None:
    """Return one profile, or None when it does not exist."""
    row = conn.execute("SELECT * FROM profiles WHERE id = ?", (profile_id,)).fetchone()
    return _profile_row(row)


def get_latest_profile(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """Return the most recently created profile, or None."""
    row = conn.execute("SELECT * FROM profiles ORDER BY id DESC LIMIT 1").fetchone()
    return _profile_row(row)


def update_profile(conn: sqlite3.Connection, profile_id: int, **changes: Any) -> bool:
    """Update profile columns; ``extracted`` / ``target_roles`` are JSON-encoded.

    Sets ``updated_at``. Returns True when a row was updated.
    """
    values: dict[str, Any] = {}
    for key, value in changes.items():
        if key in _PROFILE_JSON_FIELDS:
            values[_PROFILE_JSON_FIELDS[key]] = json.dumps(value) if value is not None else None
        elif key in _PROFILE_TEXT_FIELDS:
            values[key] = value
        else:
            raise ValueError(f"Unknown profile field: {key!r}")
    if not values:
        return False
    assignments = ", ".join(f"{column} = ?" for column in values)
    cursor = conn.execute(
        f"UPDATE profiles SET {assignments}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (*values.values(), profile_id),
    )
    conn.commit()
    return cursor.rowcount > 0


# --- jobs -------------------------------------------------------------------


def upsert_job(
    conn: sqlite3.Connection,
    *,
    source: str,
    external_id: str,
    title: str,
    remote: bool = False,
    **fields: Any,
) -> int:
    """Insert a job, or refresh it when ``(source, external_id)`` already exists.

    Returns the job id, which stays stable across refreshes so applications
    (and later networking records) keep pointing at the same row.
    """
    unknown = set(fields) - set(_JOB_FIELDS)
    if unknown:
        raise ValueError(f"Unknown job fields: {sorted(unknown)}")
    values: dict[str, Any] = {
        "source": source,
        "external_id": external_id,
        "title": title,
        "remote": 1 if remote else 0,
        **fields,
    }
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    updates = ", ".join(
        f"{column} = excluded.{column}" for column in values if column not in ("source", "external_id")
    )
    conn.execute(
        f"INSERT INTO jobs ({columns}) VALUES ({placeholders}) "
        f"ON CONFLICT (source, external_id) DO UPDATE SET {updates}",
        tuple(values.values()),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id FROM jobs WHERE source = ? AND external_id = ?", (source, external_id)
    ).fetchone()
    return int(row["id"])


def get_job(conn: sqlite3.Connection, job_id: int) -> dict[str, Any] | None:
    """Return one job, or None when it does not exist."""
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _job_row(row)


def list_jobs(conn: sqlite3.Connection, *, remote: bool | None = None) -> list[dict[str, Any]]:
    """Return jobs newest first; pass ``remote`` to filter on the remote flag."""
    if remote is None:
        rows = conn.execute("SELECT * FROM jobs ORDER BY id DESC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM jobs WHERE remote = ? ORDER BY id DESC", (1 if remote else 0,)
        ).fetchall()
    return [_job_row(row) for row in rows]


# --- contacts (tasks 21/22) ----------------------------------------------------


_CONTACT_JSON_FIELDS = {
    "past_roles": "past_roles_json",
    "education": "education_json",
    "shared_background": "shared_background_json",
}


def _contact_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Turn a contacts row into a dict with the JSON lists decoded."""
    if row is None:
        return None
    data = dict(row)
    for key, column in _CONTACT_JSON_FIELDS.items():
        raw = data.pop(column)
        data[key] = json.loads(raw) if raw else []
    return data


def create_contact(
    conn: sqlite3.Connection,
    *,
    name: str,
    headline: str = "",
    current_title: str = "",
    company: str = "",
    location: str = "",
    linkedin_url: str | None = None,
    past_roles: list[str] | None = None,
    education: list[str] | None = None,
    shared_background: list[str] | None = None,
    source_text: str | None = None,
) -> int:
    """Insert a contact and return its id. ``name`` must be non-empty."""
    if not name or not name.strip():
        raise ValueError("A contact needs a name.")
    values: dict[str, Any] = {
        "name": name.strip(),
        "headline": headline,
        "current_title": current_title,
        "company": company,
        "location": location,
        "linkedin_url": linkedin_url,
        "source_text": source_text,
        "past_roles_json": json.dumps(past_roles or []),
        "education_json": json.dumps(education or []),
        "shared_background_json": json.dumps(shared_background or []),
    }
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    cursor = conn.execute(
        f"INSERT INTO contacts ({columns}) VALUES ({placeholders})", tuple(values.values())
    )
    conn.commit()
    return int(cursor.lastrowid or 0)


def get_contact(conn: sqlite3.Connection, contact_id: int) -> dict[str, Any] | None:
    """Return one contact, or None when it does not exist."""
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    return _contact_row(row)


def list_contacts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all contacts, newest first."""
    rows = conn.execute("SELECT * FROM contacts ORDER BY id DESC").fetchall()
    return [row for row in (_contact_row(row) for row in rows) if row is not None]


def find_contact_by_name_and_company(
    conn: sqlite3.Connection, name: str, company: str
) -> dict[str, Any] | None:
    """Return the first contact whose name and company match (case-folded)."""
    rows = conn.execute("SELECT * FROM contacts").fetchall()
    name_key = name.strip().casefold()
    company_key = company.strip().casefold()
    for row in rows:
        data = dict(row)
        if data["name"].casefold() == name_key and (data["company"] or "").casefold() == company_key:
            return _contact_row(row)
    return None


# --- applications -----------------------------------------------------------


def create_application(
    conn: sqlite3.Connection,
    *,
    profile_id: int,
    job_id: int,
    status: str = "saved",
    notes: str | None = None,
) -> int:
    """Track a job for a profile and return the application id.

    Raises ``ValueError`` for an unknown status and ``sqlite3.IntegrityError``
    when the profile or job does not exist or the pair is already tracked.
    """
    _check_status(status)
    cursor = conn.execute(
        "INSERT INTO applications (profile_id, job_id, status, notes, applied_at, updated_at) "
        "VALUES (?, ?, ?, ?, CASE WHEN ? = 'applied' THEN CURRENT_TIMESTAMP END, CURRENT_TIMESTAMP)",
        (profile_id, job_id, status, notes, status),
    )
    conn.commit()
    return int(cursor.lastrowid)


def get_application(conn: sqlite3.Connection, application_id: int) -> dict[str, Any] | None:
    """Return one application, or None when it does not exist."""
    row = conn.execute("SELECT * FROM applications WHERE id = ?", (application_id,)).fetchone()
    return dict(row) if row is not None else None


def list_applications(
    conn: sqlite3.Connection, *, profile_id: int, status: str | None = None
) -> list[dict[str, Any]]:
    """Return a profile's applications with job title and company, newest update first."""
    sql = (
        "SELECT a.*, j.title AS job_title, j.company AS job_company "
        "FROM applications a JOIN jobs j ON j.id = a.job_id WHERE a.profile_id = ?"
    )
    params: list[Any] = [profile_id]
    if status is not None:
        _check_status(status)
        sql += " AND a.status = ?"
        params.append(status)
    sql += " ORDER BY a.updated_at DESC, a.id DESC"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def update_application_status(conn: sqlite3.Connection, application_id: int, status: str) -> bool:
    """Change an application's status and bump ``updated_at``.

    The first move to ``applied`` stamps ``applied_at``; later changes keep it.
    Returns True when a row was updated.
    """
    _check_status(status)
    cursor = conn.execute(
        "UPDATE applications SET status = ?, updated_at = CURRENT_TIMESTAMP, "
        "applied_at = CASE WHEN ? = 'applied' AND applied_at IS NULL "
        "THEN CURRENT_TIMESTAMP ELSE applied_at END "
        "WHERE id = ?",
        (status, status, application_id),
    )
    conn.commit()
    return cursor.rowcount > 0


def update_application_notes(conn: sqlite3.Connection, application_id: int, notes: str | None) -> bool:
    """Replace an application's notes and bump ``updated_at``. Returns True when updated."""
    cursor = conn.execute(
        "UPDATE applications SET notes = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (notes, application_id),
    )
    conn.commit()
    return cursor.rowcount > 0



def update_application_applied_at(
    conn: sqlite3.Connection, application_id: int, applied_on: date | None
) -> bool:
    """Set (or clear, with None) the date the user applied and bump ``updated_at``.

    Stored as ``YYYY-MM-DD``. Returns True when a row was updated.
    """
    value = applied_on.isoformat() if applied_on is not None else None
    cursor = conn.execute(
        "UPDATE applications SET applied_at = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (value, application_id),
    )
    conn.commit()
    return cursor.rowcount > 0


def delete_application(conn: sqlite3.Connection, application_id: int) -> bool:
    """Stop tracking a job (the job posting itself is kept). Returns True when removed."""
    cursor = conn.execute("DELETE FROM applications WHERE id = ?", (application_id,))
    conn.commit()
    return cursor.rowcount > 0


def count_applications_by_status(conn: sqlite3.Connection, *, profile_id: int) -> dict[str, int]:
    """Return ``{status: count}`` for every status in :data:`APPLICATION_STATUSES` (zeros included)."""
    counts = dict.fromkeys(APPLICATION_STATUSES, 0)
    rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM applications WHERE profile_id = ? GROUP BY status",
        (profile_id,),
    ).fetchall()
    for row in rows:
        counts[row["status"]] = int(row["n"])
    return counts


# --- networking (tasks 21/22/23) -------------------------------------------


CONTACT_REFERRAL_STATUSES = ("none", "discussed", "offered", "requested", "submitted")
MEETING_TYPES = ("coffee_chat", "informational_interview", "event", "other")
FOLLOW_UP_STATUSES = ("open", "sent", "skipped")

_CONTACT_JSON_FIELDS = {
    "past_roles": "past_roles_json",
    "education": "education_json",
    "shared_background": "shared_background_json",
}
_CONTACT_TEXT_FIELDS = (
    "name",
    "headline",
    "current_title",
    "company",
    "location",
    "linkedin_url",
    "source_text",
)


def _contact_row(row: sqlite3.Row | None) -> dict[str, Any] | None:
    """Turn a contacts row into a dict with JSON columns decoded."""
    if row is None:
        return None
    data = dict(row)
    for key, column in _CONTACT_JSON_FIELDS.items():
        raw = data.pop(column)
        data[key] = json.loads(raw) if raw else []
    return data


def create_contact(
    conn: sqlite3.Connection,
    *,
    name: str,
    headline: str | None = None,
    current_title: str | None = None,
    company: str | None = None,
    location: str | None = None,
    linkedin_url: str | None = None,
    past_roles: list[str] | None = None,
    education: list[str] | None = None,
    shared_background: list[str] | None = None,
    source_text: str | None = None,
    referral_status: str = "none",
    next_step: str | None = None,
    linked_application_id: int | None = None,
) -> int:
    """Insert a contact and return its id.

    ``past_roles``, ``education`` and ``shared_background`` are stored as
    JSON. ``referral_status`` must be one of :data:`CONTACT_REFERRAL_STATUSES`.
    """
    if not (name or "").strip():
        raise ValueError("A contact needs a name")
    if referral_status not in CONTACT_REFERRAL_STATUSES:
        raise ValueError(
            f"Unknown referral status {referral_status!r}; expected one of "
            f"{CONTACT_REFERRAL_STATUSES}"
        )
    values: dict[str, Any] = {
        "name": name.strip(),
        "headline": headline,
        "current_title": current_title,
        "company": company,
        "location": location,
        "linkedin_url": linkedin_url,
        "referral_status": referral_status,
        "next_step": next_step,
        "linked_application_id": linked_application_id,
        "source_text": source_text,
    }
    for key, column in _CONTACT_JSON_FIELDS.items():
        value = {"past_roles": past_roles, "education": education, "shared_background": shared_background}[key]
        values[column] = json.dumps(list(value)) if value is not None else None
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    cursor = conn.execute(
        f"INSERT INTO contacts ({columns}) VALUES ({placeholders})", tuple(values.values())
    )
    conn.commit()
    row_id = cursor.lastrowid
    if row_id is None:
        raise RuntimeError("create_contact: INSERT did not return a row id")
    return row_id


def get_contact(conn: sqlite3.Connection, contact_id: int) -> dict[str, Any] | None:
    """Return one contact with JSON fields decoded, or None."""
    row = conn.execute("SELECT * FROM contacts WHERE id = ?", (contact_id,)).fetchone()
    return _contact_row(row)


def list_contacts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return all contacts sorted by name (case-insensitive)."""
    rows = conn.execute(
        "SELECT * FROM contacts ORDER BY name COLLATE NOCASE, id"
    ).fetchall()
    return [row for row in (_contact_row(r) for r in rows) if row is not None]


def find_contact_by_name_and_company(
    conn: sqlite3.Connection, name: str, company: str
) -> dict[str, Any] | None:
    """One contact with the same name AND company (case-insensitive), or None."""
    row = conn.execute(
        "SELECT * FROM contacts WHERE name = ? COLLATE NOCASE "
        "AND company = ? COLLATE NOCASE LIMIT 1",
        (name.strip(), (company or "").strip()),
    ).fetchone()
    return _contact_row(row)


def update_contact_outcome(
    conn: sqlite3.Connection,
    contact_id: int,
    *,
    referral_status: str | None = None,
    next_step: str | None = None,
    linked_application_id: int | None = None,
) -> bool:
    """Update a contact's outcome fields (only the provided ones). Returns True when updated."""
    if referral_status is not None and referral_status not in CONTACT_REFERRAL_STATUSES:
        raise ValueError(
            f"Unknown referral status {referral_status!r}; expected one of "
            f"{CONTACT_REFERRAL_STATUSES}"
        )
    changes: dict[str, Any] = {}
    if referral_status is not None:
        changes["referral_status"] = referral_status
    if next_step is not None:
        changes["next_step"] = (next_step or "").strip() or None
    if linked_application_id is not None:
        changes["linked_application_id"] = linked_application_id or None
    if not changes:
        return False
    assignments = ", ".join(f"{column} = ?" for column in changes)
    cursor = conn.execute(
        f"UPDATE contacts SET {assignments} WHERE id = ?",
        (*changes.values(), contact_id),
    )
    conn.commit()
    return cursor.rowcount > 0


# --- meetings ----------------------------------------------------------------


def add_meeting(
    conn: sqlite3.Connection,
    *,
    contact_id: int,
    meeting_date: str,
    meeting_type: str,
    notes: str | None = None,
    summary: str | None = None,
    outcome: str | None = None,
) -> int:
    """Log one meeting against a contact and return its id."""
    if meeting_type not in MEETING_TYPES:
        raise ValueError(f"Unknown meeting type {meeting_type!r}; expected one of {MEETING_TYPES}")
    cursor = conn.execute(
        "INSERT INTO meetings (contact_id, meeting_date, meeting_type, notes, summary, outcome) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (contact_id, meeting_date, meeting_type, notes, summary, outcome),
    )
    conn.commit()
    row_id = cursor.lastrowid
    if row_id is None:
        raise RuntimeError("add_meeting: INSERT did not return a row id")
    return row_id


def list_meetings(conn: sqlite3.Connection, *, contact_id: int) -> list[dict[str, Any]]:
    """A contact's meetings, newest first."""
    rows = conn.execute(
        "SELECT * FROM meetings WHERE contact_id = ? ORDER BY meeting_date DESC, id DESC",
        (contact_id,),
    ).fetchall()
    return [dict(row) for row in rows]


# --- follow-ups ---------------------------------------------------------------


def create_follow_up(conn: sqlite3.Connection, *, contact_id: int, due_date: str) -> int:
    """Schedule a follow-up for a contact and return its id."""
    cursor = conn.execute(
        "INSERT INTO follow_ups (contact_id, due_date, status) VALUES (?, ?, 'open')",
        (contact_id, due_date),
    )
    conn.commit()
    row_id = cursor.lastrowid
    if row_id is None:
        raise RuntimeError("create_follow_up: INSERT did not return a row id")
    return row_id


def get_follow_up(conn: sqlite3.Connection, follow_up_id: int) -> dict[str, Any] | None:
    """Return one follow-up (with contact name/company), or None."""
    row = conn.execute(
        "SELECT f.*, c.name AS contact_name, c.company AS contact_company "
        "FROM follow_ups f JOIN contacts c ON c.id = f.contact_id WHERE f.id = ?",
        (follow_up_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def list_follow_ups(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """The follow-up queue: all items sorted by due date (soonest first)."""
    rows = conn.execute(
        "SELECT f.*, c.name AS contact_name, c.company AS contact_company "
        "FROM follow_ups f JOIN contacts c ON c.id = f.contact_id "
        "ORDER BY f.due_date ASC, f.id ASC"
    ).fetchall()
    return [dict(row) for row in rows]


def set_follow_up_draft(conn: sqlite3.Connection, follow_up_id: int, draft: str) -> bool:
    """Store the drafted follow-up email (task 24 writes here). Returns True when updated."""
    cursor = conn.execute(
        "UPDATE follow_ups SET draft = ? WHERE id = ?", (draft, follow_up_id)
    )
    conn.commit()
    return cursor.rowcount > 0


def mark_follow_up(conn: sqlite3.Connection, follow_up_id: int, status: str) -> bool:
    """Mark a follow-up as sent or skipped (reopened items go back to open)."""
    if status not in FOLLOW_UP_STATUSES:
        raise ValueError(f"Unknown follow-up status {status!r}; expected one of {FOLLOW_UP_STATUSES}")
    cursor = conn.execute(
        "UPDATE follow_ups SET status = ? WHERE id = ?", (status, follow_up_id)
    )
    conn.commit()
    return cursor.rowcount > 0


# --- referrals (task 21 query, consumed by the Tracker badge) ----------------


def referral_statuses(conn: sqlite3.Connection, *, profile_id: int) -> dict[int, str]:
    """Return ``{job_id: referral status}`` for a profile's tracked jobs.

    A job counts as having a referral when a contact lists it as their
    linked application and the referral status is anything but 'none'.
    """
    rows = conn.execute(
        "SELECT a.job_id AS job_id, c.referral_status AS referral_status "
        "FROM contacts c "
        "JOIN applications a ON a.id = c.linked_application_id "
        "WHERE a.profile_id = ? AND c.referral_status IS NOT NULL "
        "AND c.referral_status != 'none'",
        (profile_id,),
    ).fetchall()
    return {row["job_id"]: row["referral_status"] for row in rows}


# --- resumes ----------------------------------------------------------------


def create_resume(
    conn: sqlite3.Connection,
    *,
    profile_id: int,
    filename: str,
    file_type: str,
    raw_text: str,
    parser: str,
) -> int:
    """Store one parsed resume upload and return its id.

    ``file_type`` must be ``'pdf'`` or ``'docx'`` (the resumes CHECK allows
    only those values).
    """
    if file_type not in ("pdf", "docx"):
        raise ValueError(f"Unknown file type {file_type!r}; expected 'pdf' or 'docx'")
    cursor = conn.execute(
        "INSERT INTO resumes (profile_id, filename, file_type, raw_text, parser) "
        "VALUES (?, ?, ?, ?, ?)",
        (profile_id, filename, file_type, raw_text, parser),
    )
    conn.commit()
    row_id = cursor.lastrowid
    if row_id is None:  # unreachable for a successful INSERT
        raise RuntimeError("create_resume: INSERT did not return a row id")
    return row_id


def list_resumes(conn: sqlite3.Connection, *, profile_id: int) -> list[dict]:
    """Return a profile's resume uploads, newest first."""
    rows = conn.execute(
        "SELECT * FROM resumes WHERE profile_id = ? ORDER BY id DESC", (profile_id,)
    ).fetchall()
    return [dict(row) for row in rows]


def get_latest_resume(conn: sqlite3.Connection, *, profile_id: int) -> dict | None:
    """Return a profile's most recent resume upload, or None."""
    row = conn.execute(
        "SELECT * FROM resumes WHERE profile_id = ? ORDER BY id DESC LIMIT 1", (profile_id,)
    ).fetchone()
    return dict(row) if row is not None else None


# --- matches ----------------------------------------------------------------


def _match_row(row: sqlite3.Row | None) -> dict | None:
    """Turn a matches row into a dict with the skill lists decoded."""
    if row is None:
        return None
    data = dict(row)
    data["matched_skills"] = json.loads(data.pop("matched_skills_json")) if data.get("matched_skills_json") else []
    data["missing_skills"] = json.loads(data.pop("missing_skills_json")) if data.get("missing_skills_json") else []
    return data


def create_or_update_match(
    conn: sqlite3.Connection,
    *,
    resume_id: int,
    job_id: int,
    score: int,
    matched_skills: list[str],
    missing_skills: list[str],
    explanation: str,
    model: str | None,
) -> int:
    """Store a match verdict, refreshing it when the pair already has one.

    Returns the match id, which stays stable across refreshes. ``score`` must
    be an integer 0..100 (the matches CHECK enforces it at the DB level too).
    """
    if not isinstance(score, int) or not 0 <= score <= 100:
        raise ValueError(f"score must be an integer in 0..100, got {score!r}")
    conn.execute(
        "INSERT INTO matches (resume_id, job_id, score, matched_skills_json, "
        "missing_skills_json, explanation, model) VALUES (?, ?, ?, ?, ?, ?, ?) "
        "ON CONFLICT (resume_id, job_id) DO UPDATE SET "
        "score = excluded.score, matched_skills_json = excluded.matched_skills_json, "
        "missing_skills_json = excluded.missing_skills_json, "
        "explanation = excluded.explanation, model = excluded.model",
        (
            resume_id,
            job_id,
            score,
            json.dumps(matched_skills),
            json.dumps(missing_skills),
            explanation,
            model,
        ),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id FROM matches WHERE resume_id = ? AND job_id = ?", (resume_id, job_id)
    ).fetchone()
    return int(row["id"])


def get_match(conn: sqlite3.Connection, *, resume_id: int, job_id: int) -> dict | None:
    """Return one match, or None when the pair has not been scored."""
    row = conn.execute(
        "SELECT * FROM matches WHERE resume_id = ? AND job_id = ?", (resume_id, job_id)
    ).fetchone()
    return _match_row(row)


def list_matches(conn: sqlite3.Connection, *, profile_id: int) -> list[dict]:
    """Return a profile's match verdicts with job details, best score first."""
    rows = conn.execute(
        "SELECT m.*, j.title AS job_title, j.company AS job_company "
        "FROM matches m "
        "JOIN resumes r ON r.id = m.resume_id "
        "JOIN jobs j ON j.id = m.job_id "
        "WHERE r.profile_id = ? "
        "ORDER BY m.score DESC, m.id DESC",
        (profile_id,),
    ).fetchall()
    return [row for row in (_match_row(row) for row in rows) if row is not None]


# --- generated documents ----------------------------------------------------


#: Kinds the generated_documents table CHECK allows.
GENERATED_DOCUMENT_KINDS = ("cover_letter", "resume_suggestions")


def create_generated_document(
    conn: sqlite3.Connection,
    *,
    profile_id: int,
    job_id: int | None = None,
    kind: str,
    content: str,
    model: str | None = None,
) -> int:
    """Store one AI-generated draft and return its id.

    ``kind`` must be ``'cover_letter'`` or ``'resume_suggestions'`` (the
    table's CHECK constraint); anything else raises ``ValueError``. NOTE:
    the same helpers are also added by task 13's branch — whoever merges
    second drops their copy. Drafts are linked to the job that inspired them.
    """
    if kind not in GENERATED_DOCUMENT_KINDS:
        raise ValueError(f"Unknown document kind {kind!r}; expected one of {GENERATED_DOCUMENT_KINDS}")
    cursor = conn.execute(
        "INSERT INTO generated_documents (profile_id, job_id, kind, content, model) "
        "VALUES (?, ?, ?, ?, ?)",
        (profile_id, job_id, kind, content, model),
    )
    conn.commit()
    return int(cursor.lastrowid)


def list_generated_documents(
    conn: sqlite3.Connection, *, profile_id: int, kind: str | None = None
) -> list[dict]:
    """Return a profile's generated documents, newest first."""
    sql = "SELECT * FROM generated_documents WHERE profile_id = ?"
    params: list[Any] = [profile_id]
    if kind is not None:
        sql += " AND kind = ?"
        params.append(kind)
    sql += " ORDER BY id DESC"
    return [dict(row) for row in conn.execute(sql, params).fetchall()]


def get_latest_generated_document(
    conn: sqlite3.Connection, *, profile_id: int, job_id: int, kind: str
) -> dict | None:
    """Return the newest draft for one (profile, job, kind), or None."""
    row = conn.execute(
        "SELECT * FROM generated_documents "
        "WHERE profile_id = ? AND job_id = ? AND kind = ? "
        "ORDER BY id DESC LIMIT 1",
        (profile_id, job_id, kind),
    ).fetchone()
    return dict(row) if row is not None else None


def update_generated_document_content(
    conn: sqlite3.Connection, document_id: int, content: str
) -> bool:
    """Replace a draft's content in place. Returns True when a row was updated."""
    cursor = conn.execute(
        "UPDATE generated_documents SET content = ? WHERE id = ?", (content, document_id)
    )
    conn.commit()
    return cursor.rowcount > 0
