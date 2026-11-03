# CareerPilot database schema

SQLite schema (version `1`, `SCHEMA_VERSION` in `careerpilot/db.py`), managed with the
stdlib `sqlite3` module — no ORM. Every table has `id INTEGER PRIMARY KEY` and
`created_at TEXT DEFAULT CURRENT_TIMESTAMP`. Foreign keys are enforced per connection
(`PRAGMA foreign_keys = ON`).

## Tables

### profiles

One row per app user. Holds identity and job-search preferences.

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

Unique per `(source, external_id)` — refetching a listing never duplicates it. Both
columns are NOT NULL: SQLite treats NULLs as distinct in UNIQUE indexes, so NULL would
silently defeat deduplication. The curated sample jobs must carry a stable
`external_id` (e.g. the sample file's id).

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
| applied_at | When the user applied |
| updated_at | Last status-change timestamp |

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

## Migrations

`PRAGMA user_version` is stamped with `SCHEMA_VERSION` (1) at `init_db` time.
Bump `SCHEMA_VERSION` and add `ALTER TABLE` statements in `careerpilot/db.py` when the
schema evolves.
