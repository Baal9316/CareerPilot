# CareerPilot

AI-powered job search assistant — MBAX 6418 final project (CU Boulder, Leeds School of Business).

CareerPilot helps job seekers get from "resume" to "referral" in one place. It turns your resume (and optionally your LinkedIn profile) into a structured profile, matches you against real postings with plain-language explanations, drafts application materials grounded only in what you've actually done, and tracks the networking that leads to referrals.

> All AI output is **advisory** — you review and approve everything before it's used.

![App screenshot](images/screenshot.png "CareerPilot — Profile page")
*Screenshot placeholder — final screenshot to be added before submission.*

## Quick start

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env          # then fill in LLM_API_KEY (see docs/setup.md)
.venv/bin/python scripts/init_db.py
.venv/bin/streamlit run app.py
```

Full setup (Python version, environment, sample data, troubleshooting): **[docs/setup.md](docs/setup.md)**.

## What it does

1. **Build your AI profile** — upload a resume (PDF/DOCX) and optionally a LinkedIn profile (PDF or pasted text — never scraped). The LLM extracts a structured profile, merges the two sources flagging disagreements, and infers 3–5 target roles with the evidence behind each. You confirm or edit everything.
2. **Find jobs** — browse the curated sample postings or live postings via the optional Adzuna API, pre-filtered to your confirmed target roles, with location/type/pay/remote/experience filters.
3. **See how you match** — every job gets an explainable compatibility score: what matches, what's missing, and why.
4. **Draft application materials** — grounded cover letters (tone/length options, editable, export as .txt/.docx) and resume improvement suggestions: bullet rewrites using the posting's language, reordering advice, and keywords you already support — with a factuality check that flags anything not in your resume.
5. **Track applications** — saved → applied → interviewing → offer → rejected, with notes and dates.
6. **Ask your own data questions** — a career Q&A chat grounded in your profile, saved jobs and network.
7. **Manage your network** — import contacts from a LinkedIn PDF or pasted text (shared-background hints included), browse them with details, log meetings, and track follow-ups.

## Pages

Home · Profile · Jobs · Matches · Drafts (cover letters + resume suggestions) · Tracker · Networking · Chat

## Features in the repo today

| Feature | Where | Notes |
| --- | --- | --- |
| Resume/LinkedIn upload + AI profile build (T08) | Profile page | Target-role inference, source-merge flags |
| Job search + filters (T09) | Jobs page | Sample dataset or Adzuna; target-role pre-filter |
| Match scoring (T11) | Matches page | LLM verdict with keyword-overlap fallback |
| Cover letters (T12) | Drafts → Cover letter | Tone/length, SQLite storage, .txt/.docx export |
| Resume suggestions + factuality check (T13) | Drafts → Resume suggestions | Rewrites, reordering, keywords, gaps |
| Tracker (T10) | Tracker page | Statuses, notes, dates, two-step remove |
| Contact import (T22) | Networking page | LinkedIn PDF/paste, shared background, duplicate warning |
| Contacts, meetings, follow-ups (T23) | Networking page | Contacts list & details, meeting log, follow-up queue, Tracker referral badge |
| Career chat (T14) | Chat page | Budgeted context from the user's own data |
| Home landing + theme (T25) | Home page | Sky/clouds theme applied app-wide |

## Documentation

- **[docs/setup.md](docs/setup.md)** — environment, secrets, sample data, running, testing
- **[docs/architecture.md](docs/architecture.md)** — modules, data flow, database, Mermaid diagram
- **[docs/models_and_apis.md](docs/models_and_apis.md)** — every model/API, where it's called, missing-key behavior
- **docs/database.md** — schema and migrations detail

## Evaluation (task 15)
- Fake eval data (5 resumes, 10 jobs, expected matches, 5 meeting notes) lives in `eval/data/`.
- `python eval/run_eval.py` runs matching, cover letters, resume suggestions, meeting summaries and follow-up emails on it and writes `eval/reports/eval_report.md`: match-ranking agreement, possible invented facts, referral-status accuracy and action-item recall. Needs `LLM_*` in `.env`; `--offline` runs the keyword matcher only.
- Details: `eval/README.md`.

## Database
- Create or upgrade: `python scripts/init_db.py` (path from `DATABASE_PATH`, default `data/careerpilot.db`)
- Schema, migrations and data-access functions: see `docs/database.md`

## Project status

All core features merged to `main` (T01–T16, T22, T23, T25; T24 in review). See the task tracker (CareerPilot_Team_Task_Tracker) for delivery-phase status.
