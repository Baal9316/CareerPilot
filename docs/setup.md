# Setup

How to go from an empty checkout to a running app, tested. These steps are
verified by recloning the repo into a fresh folder and following them
top-to-bottom (see "Verification" at the end).

## 1. Python version

**Python 3.11** is required (3.10+ works; 3.9 does not — Streamlit 1.66
needs a newer interpreter). Check with:

```bash
python3.11 --version   # Python 3.11.x
```

On macOS with `uv` installed, `uv venv -p 3.11` is a fast alternative to
step 2. If `python3.11` is not on your PATH, use its full path (e.g.
`~/.local/bin/python3.11`) in the commands below.

## 2. Install

```bash
git clone <repo-url> CareerPilot && cd CareerPilot
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Verify the install:

```bash
.venv/bin/python -c "import streamlit, openai, pymupdf; print('deps ok')"
```

## 3. Configure secrets (.env)

The app reads configuration from environment variables, optionally seeded
from a `.env` file. `.env` is gitignored — never commit it.

```bash
cp .env.example .env
```

Open `.env` and set at least:

- `LLM_API_KEY` — the class API key for the course LLM endpoints. The URLs
  and model names in `.env.example` are the course defaults and usually need
  no changes.

All other keys may be left blank — the app degrades gracefully (see
docs/models_and_apis.md for exactly what happens when each key is missing).

## 4. Create the database

```bash
.venv/bin/python scripts/init_db.py
```

This prints the database path (default `data/careerpilot.db`) and the tables
it created. The database is also created automatically on first app use;
this step just does it explicitly.

## 5. Seed sample data

There is no manual seeding step: the app ships a curated sample job dataset
(`data/sample_jobs.json`, 30 postings), which is loaded and stored the first
time you open the **Jobs** or **Matches** page (and whenever no API key is
configured).

Contact data is intentionally user-entered (contacts are personal data) —
add one via the **Networking → Add a contact** flow. Use a made-up profile
for testing.

Resume uploads are also user-provided; any PDF/DOCX with a text layer works
for testing.

## 6. Run the app

```bash
.venv/bin/streamlit run app.py
```

Open the printed URL (default http://localhost:8501). Start on the **Profile**
page: upload a resume, optionally paste LinkedIn text, and click
**Build profile with AI** — the rest of the app unlocks from there (matching,
drafts and chat all need a profile).

## 7. Run the tests

```bash
.venv/bin/pytest -q
```

All tests are hermetic: they use a temporary database and a faked LLM — no
network or keys needed. Expected: **282+ passing, 0 failures**.

## 8. Optional checks

- Endpoint connectivity: `.venv/bin/python scripts/check_endpoints.py`
  (uses the configured `.env` values).

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `LLM is not configured` | `.env` missing or `LLM_API_KEY` blank — complete step 3 and restart the app |
| `Could not process the resume` | File is scanned/image-only PDF (no text layer) — upload a text-based PDF/DOCX; OCR support is planned |
| App starts but Jobs shows sample data | Expected without `ADZUNA_APP_ID/KEY` — that's the designed fallback |
| `ModuleNotFoundError` | You're using Python 3.9 or the venv wasn't activated/installed — redo steps 1–2 |

## Verification

This document is validated, not aspirational: the repo was cloned into a
fresh folder, the commands above were run top-to-bottom, the full test suite
passed, and the app booted with the sample data — see the T18 commit notes.
If any step here fails for you, open an issue on the repo.
