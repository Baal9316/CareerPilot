# CareerPilot
AI-powered job search assistant — MBAX 6418 final project (CU Boulder, Leeds School of Business).
Status: project setup in progress.

## Run
- Install: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`
- Tests: `.venv/bin/pytest -q`
- App: `.venv/bin/streamlit run app.py`

## Pages
Profile (resume upload + extracted profile) · Jobs (search & filters) · Matches · Drafts (cover letters & resume suggestions) · Tracker (applications) · Networking (contacts, meetings, follow-ups) · Chat (career Q&A)

## Database
- Create or upgrade: `python scripts/init_db.py` (path from `DATABASE_PATH`, default `data/careerpilot.db`)
- Schema, migrations and data-access functions: see `docs/database.md`
