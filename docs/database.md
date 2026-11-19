# CareerPilot database schema

SQLite schema (version `2`, `SCHEMA_VERSION` in `careerpilot/db.py`), managed with the
stdlib `sqlite3` module — no ORM. Every table has `id INTEGER PRIMARY KEY` and
`created_at TEXT DEFAULT CURRENT_TIMESTAMP`. Foreign keys are enforced per connection
(`PRAGMA foreign_keys = ON`).

The database file lives at `DATABASE_PATH` (default `data/careerpilot.db`, ignored by git).
`init_db()` creates any missing tables, upgrades older databases and is safe to call on
every app start. Pages read and write through `careerpilot/repository.py`, never raw SQL.

## Tables

### schema_version

One row per schema version applied to this database.

| Column | Purpose |
| --- | --- |
| version | Schema version number (primary key) |
| applied_at | When that version was applied |

### profiles

One row per app user. Holds identity, job-search preferences, the raw uploaded text and
what the LLM extracted from it.

| Column | Purpose |
| --- | --- |
| id | Primary key |
| created_at | Row creation timestamp (UTC, SQLite default) |
| name | User's name |
| email | User's email |
| desired_title | Preferred job title |
| location | Preferred location |
| experience_level | e.g. entry / mid / senior |
| work_arrangement | `remote`, `hybrid`, `onsite`, or `any` (CHECK) |
| updated_at | Last profile update timestamp |
| raw_resume_text | Raw text of the uploaded resume (stored as data, never run as instructions) |
| raw_linkedin_text | Raw text of the user's own LinkedIn profile |
| extracted_json | LLM-extracted profile (skills, education, experience) as JSON |
| target_roles_json | Inferred target roles as a JSON list of strings |

### resumes

Parsed resume versions, owned by one profile. A profile can have several uploads over time.

| Column | Purpose |
| --- | --- |
| id | Primary key |
| created_at | Row creation timestamp |
| profile_id | Owning profile (FK → profiles, CASCADE) |
| filename | Original uploaded filename |
| file_type | `pdf` or `docx` (CHECK / NOT NULL) |
| raw_text | Extracted text (dots.mocr or PyMuPDF/python-docx fallback) |
| parsed_json | Structured extraction (skills, education, experience) |
| parser | Parser used (e.g. `dots.mocr`, `pymupdf`, `python-docx`) |

### jobs

Job postings from Adzuna or the curated sample dataset.

| Column | Purpose |
| --- | --- |
| id | Primary key |
| created_at | Row creation timestamp |
| source | `adzuna` or `sample` (CHECK / NOT NULL) |
| external_id | Id from the source system (NOT NULL) |
| title | Job title (NOT NULL) |
| company | Employer name |
| location | Job location |
| description | Full job description text |
| salary_min | Minimum salary (REAL, source-provided) |
| salary_max | Maximum salary (REAL, source-provided) |
| url | Original listing URL |
| posted_at | When the listing was posted (source value) |
| fetched_at | When CareerPilot fetched the listing |
| remote | `1` for remote roles, `0` otherwise (CHECK, default `0`) |

Unique per `(source, external_id)` — refetching a listing never duplicates it. Both
columns are NOT NULL: SQLite treats NULLs as distinct in UNIQUE indexes, so NULL would
silently defeat deduplication. The curated sample jobs must carry a stable
`external_id` (e.g. the sample file's id). `repository.upsert_job` refreshes an existing
row in place, so its `id` (and anything linked to it) stays stable.

### matches

Explainable resume-to-job scores — advisory estimates, never hiring predictions.

| Column | Purpose |
| --- | --- |
| id | Primary key |
| created_at | Row creation timestamp |
| resume_id | Scored resume (FK → resumes, CASCADE) |
| job_id | Scored job (FK → jobs, CASCADE) |
| score | 0–100 compatibility score (CHECK) |
| matched_skills_json | Skills the resume satisfies |
| missing_skills_json | Skills the job asks for but the resume lacks |
| explanation | Free-text explanation of the match |
| model | LLM that produced the match |

Unique per `(resume_id, job_id)` — one score per pair.

### applications

Job-application tracking per profile.

| Column | Purpose |
| --- | --- |
| id | Primary key |
| created_at | Row creation timestamp |
| profile_id | Applicant (FK → profiles, CASCADE) |
| job_id | Job (FK → jobs, CASCADE) |
| status | `saved`, `applied`, `interviewing`, `offer`, `rejected`, `withdrawn` (CHECK / NOT NULL, default `saved`) |
| notes | User notes on the application |
| applied_at | When the user applied; set automatically on the first move to `applied` |
| updated_at | Last change timestamp (status or notes) |

Unique per `(profile_id, job_id)` — one application row per user/job pair.

### generated_documents

AI-drafted materials, kept so users can review and reuse them.

| Column | Purpose |
| --- | --- |
| id | Primary key |
| created_at | Row creation timestamp |
| profile_id | Owner (FK → profiles, CASCADE) |
| job_id | Target job (FK → jobs, SET NULL; kept when the job is deleted) |
| kind | `cover_letter` or `resume_suggestions` (CHECK / NOT NULL) |
| content | Drafted text (NOT NULL) |
| model | LLM that generated the content |

### Networking (planned, task 21)

Contacts, meetings, referrals and follow-ups will be added by the version 3 migration.
They link to postings through a nullable `job_id REFERENCES jobs(id) ON DELETE SET NULL`,
so a contact or referral outlives a deleted posting.

## Indexes

- Foreign-key columns: `resumes.profile_id`, `matches.resume_id`, `matches.job_id`,
  `applications.profile_id`, `applications.job_id`,
  `generated_documents.profile_id`, `generated_documents.job_id`
- `applications.status` (filtering the tracker dashboard)

## ER diagram

```mermaid
erDiagram
    profiles ||--o{ resumes : "has"
    profiles ||--o{ applications : "tracks"
    profiles ||--o{ generated_documents : "generates"
    resumes ||--o{ matches : "scored by"
    jobs ||--o{ matches : "scored in"
    jobs ||--o{ applications : "applied to"
    jobs o|--o{ generated_documents : "targets"
```

## Data access (`careerpilot/repository.py`)

| Area | Functions |
| --- | --- |
| Profiles | `create_profile`, `get_profile`, `get_latest_profile`, `update_profile` |
| Jobs | `upsert_job`, `get_job`, `list_jobs(remote=...)` |
| Applications | `create_application`, `get_application`, `list_applications(profile_id, status=...)`, `update_application_status`, `update_application_notes`, `update_application_applied_at`, `delete_application`, `count_applications_by_status` |
| Networking (placeholder) | `referral_statuses` — empty until task 21 adds referral data |

Each function takes a connection from `db.get_connection()` and returns plain dicts
(`extracted` / `target_roles` decoded from JSON, `remote` as a bool). Values are always
bound as SQL parameters.

## Migrations

`init_db()` reads the current version from `schema_version` (or `PRAGMA user_version` for
databases created before that table existed). A fresh database gets the full schema; an
older one runs the statements in `MIGRATIONS` for each newer version. The new version is
recorded in `schema_version` and mirrored in `PRAGMA user_version`. A database newer than
the code is refused with an error.

To change the schema: bump `SCHEMA_VERSION`, update `SCHEMA_SQL` for fresh databases, and
add the matching `ALTER TABLE` / `CREATE TABLE` statements under the new version in
`MIGRATIONS`.
