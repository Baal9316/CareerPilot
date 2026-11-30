# Architecture

CareerPilot is a Streamlit multipage app backed by SQLite, with all AI calls
routed through one shared LLM client. This document is written for someone
reading the code for the first time.

## Layers

```
app.py                      entry point: st.navigation over the pages
careerpilot/
  pages/                    one module per page, each exposing render()
  config.py                 Settings dataclass from env / .env (secrets masked)
  state.py                  ONLY module that touches st.session_state
  db.py                     SQLite schema, migrations, connections (v3)
  repository.py             data access: every table, plain dicts in/out
  llm.py                    shared OpenAI-compatible chat client + validated_json
  parsing.py                PDF/DOCX text extraction (pymupdf / python-docx)
  schemas.py                pydantic models shared by features
  profiling.py              T08: resume/LinkedIn -> ProfileExtract + target roles
  suggestions.py            T13: improvements + check_suggestion_factuality
  matching.py               T11: match scoring (LLM verdict + deterministic fallback)
  cover_letters.py          T12: grounded cover-letter generation + docx export
  contacts.py               T22: contact extraction + duplicate check
  jobdata.py                T07: job sources (sample file / Adzuna) behind one API
  job_filters.py            T09: pure filter/facet functions (no Streamlit)
  logos.py                  T09: company logo URLs with fallback
scripts/
  init_db.py                create/upgrade the database
  check_endpoints.py        probe configured API endpoints
  make_export.sh            (delivery phase) zip export excluding secrets
data/sample_jobs.json       30 curated postings (the offline job source)
tests/                      pytest suite (~280 tests), hermetic (tmp DB + fake LLM)
```

Conventions that keep the codebase coherent:

- **Pages never touch `st.session_state` directly** — they go through
  `careerpilot.state`, so session keys live in one file.
- **LLM calls go through `careerpilot.llm`** — features accept any duck-typed
  client exposing `complete_json(messages, *, max_tokens)`, which is what
  makes them testable with a fake; `llm.validated_json` implements the
  shared "validate with pydantic, retry once on model-side failure" rule.
- **Feature modules are Streamlit-free** (profiling, matching, suggestions,
  contacts, job_filters, jobdata, cover_letters) — UI lives in `pages/`,
  logic lives in the module.

## Data flow

1. **Profile** (T08): upload → `parsing.extract_text` → stored raw on
   `profiles` → "Build profile with AI" sends resume (+ optional LinkedIn
   text) to the LLM → `ProfileExtract` + target roles, pydantic-validated →
   `profiles.extracted_json` / `target_roles_json` → the editable form
   writes back the confirmed version.
2. **Jobs** (T07/T09): `jobdata.fetch_and_store_jobs` (Adzuna if keys
   configured, else `data/sample_jobs.json`) → `jobs` table →
   `job_filters.apply_filters` (target roles from step 1 pre-filter) →
   session-state cache of the last search → saving a job inserts an
   `applications` row (`saved`).
3. **Matches** (T11): pick a job → `matching.match_resume_to_job` —
   LLM verdict if configured, `deterministic_match` keyword-overlap
   fallback otherwise → `matches` table (idempotent per resume+job).
4. **Drafts** (T12/T13): pick a saved application → cover letter or
   suggestions generated grounded in `profiles.extracted_json` + the job →
   `generated_documents` (`kind='cover_letter' | 'resume_suggestions'`).
   Suggestions rewrites pass through `check_suggestion_factuality` (numbers/
   employers/tools must appear in the resume text).
5. **Networking** (T22): paste/upload a contact's LinkedIn → LLM extracts
   `ContactDraft` + shared background (vs. the user's own profile) →
   editable preview → `contacts` table (duplicate name+company warning).
6. **Tracker** (T10): reads `applications`, status changes stamp
   `applied_at` on first move to `applied`, two-step remove.

## Database (schema v3)

All tables are created/upgraded by `careerpilot.db.init_db()` via
`SCHEMA_SQL` + `MIGRATIONS` (version tracked in `schema_version` and
`PRAGMA user_version`). Detail in docs/database.md.

| Table | Purpose |
| --- | --- |
| `profiles` | one user: raw resume/LinkedIn text, extracted JSON, target roles JSON, contact columns |
| `resumes` | every uploaded file: filename, type, parser, raw text |
| `jobs` | postings (`source` + `external_id` unique; Adzuna or sample) |
| `matches` | one verdict per (resume, job): score, matched/missing skills, explanation, model |
| `applications` | one row per saved job per profile: status pipeline, notes, applied date |
| `generated_documents` | cover letters and suggestion sets, linked to profile + job |
| `contacts` | imported network: profile fields, shared background, source text |
| `schema_version` | migration bookkeeping |

## Component diagram

```mermaid
flowchart LR
    U[User] --> P[Profile page]
    U --> J[Jobs page]
    U --> M[Matches page]
    U --> D[Drafts page]
    U --> T[Tracker page]
    U --> N[Networking page]

    P --> PRS[parsing.py]
    P --> PROF[profiling.py]
    J --> JD[jobdata.py]
    J --> JF[job_filters.py]
    M --> MAT[matching.py]
    D --> CL[cover_letters.py]
    D --> SUG[suggestions.py]
    N --> CON[contacts.py]

    PROF --> LLM[llm.py — shared client]
    MAT --> LLM
    CL --> LLM
    SUG --> LLM
    CON --> LLM
    LLM --> E1[Course chat LLM — port 9001]

    PRS --> DB[(SQLite — db.py + repository.py)]
    JD --> DB
    J --> DB
    T --> DB
    M --> DB
    D --> DB
    N --> DB

    JD -. optional .-> ADZ[Adzuna API]
```

Note: all feature modules talk to the database exclusively through
`repository.py` — pages never write SQL.
