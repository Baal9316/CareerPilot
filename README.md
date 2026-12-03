# CareerPilot
AI-powered job search assistant — MBAX 6418 final project (CU Boulder, Leeds School of Business).

## Quick start
```
git clone https://github.com/Baal9316/CareerPilot.git
cd CareerPilot
python -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # optional: add API keys (see below)
.venv/bin/streamlit run app.py
```
The app opens at http://localhost:8501. Upload a resume on the Profile page to get started; everything else (job search, matches, drafts, tracker, networking, chat) works from there.

## Run
- Install: `python -m venv .venv && .venv/bin/pip install -r requirements.txt`
- Tests: `.venv/bin/pytest -q`
- App: `.venv/bin/streamlit run app.py`
- Your most recent saved profile reopens automatically when you refresh or restart the app; uploading a resume again updates that profile instead of creating a new one.

## API keys (optional)
The app runs fully on curated sample data without keys. For live features, set
`ADZUNA_APP_ID` / `ADZUNA_APP_KEY` (real job search) and
`LLM_BASE_URL` / `LLM_MODEL` / `LLM_API_KEY` (AI profile, matches, drafts, chat)
in `.env` — see `.env.example` for the field names. Keys are read on every request;
no restart needed after saving.

## Pages
Profile (resume upload + AI profile) · Jobs (search & filters) · Matches · Drafts (cover letters & resume suggestions) · Tracker (applications) · Networking (contacts, meetings, follow-ups) · Chat (career Q&A)

## AI profile (T08)
- After uploading a resume, optionally add a LinkedIn profile (PDF upload or pasted text) and click **Build profile with AI**.
- The LLM extracts a structured profile (name, contacts, headline, skills, education, experience, summary), merges the two sources — keeping both renderings and flagging disagreements when they conflict — and infers 3–5 target roles with the evidence behind each (LinkedIn headline and "open to" roles are strong signals).
- The result appears in an editable form with target roles as confirm/remove/add chips; saving writes it to the `profiles` table (`extracted_json`, `target_roles_json`).
- Set `LLM_BASE_URL`, `LLM_MODEL` and `LLM_API_KEY` in `.env` (see `.env.example`) — the LLM is only called when you click the build button.

## Resume suggestions (T13)
- On the Drafts page, pick a **saved job** and generate resume suggestions: bullet rewrites using the posting's language, reordering advice, and keywords the resume already supports but does not state explicitly.
- The LLM never adds skills or experience the profile lacks — those are listed separately as **"Gaps — add only if true for you"**.
- Every rewrite runs through a **deterministic factuality check** that flags any number, employer or tool not found in the resume text (advisory; the user decides).
- Drafts are stored in the `generated_documents` table (`kind='resume_suggestions'`) with the model that produced them.

## Job data
- Curated sample postings (default): `data/sample_jobs.json` — 30 varied, realistic roles across levels, locations and remote options. Used whenever no live API is configured.
- Optional live search: set `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and `ADZUNA_COUNTRY` in `.env`. The app then queries Adzuna with your confirmed target roles; if the key is missing or the API fails, it falls back to the sample set and shows a notice. Jobs are stored in SQLite without duplicates (`source` + `external_id` are unique).

## Drafts
- Cover letters: on the Drafts page, pick a saved job, choose tone (formal/warm) and length (short/standard), and generate a letter grounded ONLY in your confirmed profile and that posting. The letter is editable, saves to SQLite linked to the job, and downloads as `.txt` or `.docx`. The "Resume items this letter used" list shows what the letter leaned on.
- Resume improvement suggestions land with task 13 (same page, second tab).

## Tracker
- Shows a count per status (saved, applied, interviewing, offer, rejected, withdrawn) and lists your tracked jobs grouped by status, or filtered to one status.
- On each job you can change the status, set the date you applied, edit notes, and remove it (with a confirmation step). Moving a job to "applied" for the first time fills in today's date unless you enter a different one.
- A "Referral" badge appears on a job once the networking tracker (task 21) records a referral for it; until then nothing is shown.
- Jobs get onto the tracker from the Jobs/Matches pages (their "save" buttons are separate tasks).

## Networking
- Contacts: import from a LinkedIn profile PDF or pasted text (never scraped), edit before saving, duplicate warning.
- Meetings: log a meeting, then "Summarize with AI" — the LLM suggests a summary, action items, referral status, next step and a follow-up date, shown as editable suggestions that are saved only when you confirm.
- Follow-ups: scheduled queue sorted by due date (overdue highlighted). "Open draft" generates an email in your chosen kind (thank-you, follow-up, referral request, check-in) grounded only in the meeting notes — a draft never claims a referral the notes don't mention. Edit subject/body, save to SQLite, and open it in your mail client via a `mailto:` link. Emails are never sent automatically; mark sent/skipped yourself.
- Expand your network (task 25): the Networking → Expand network tab compares the companies behind your saved applications with your contacts. A company is a gap when you have no contact there — or contacts but no referral beyond "none" — and gaps are ranked by how actively you're pursuing each job (interviewing first). For each gap, "Suggest who to reach out to" asks the LLM for 2-3 kinds of people worth reaching (never naming real people) plus a connection message under 300 characters you can copy. With no saved jobs yet, the gaps come from your confirmed target roles instead.

## Evaluation (task 15)
- Fake eval data (5 resumes, 10 jobs, expected matches, 5 meeting notes) lives in `eval/data/`.
- `python eval/run_eval.py` runs matching, cover letters, resume suggestions, meeting summaries and follow-up emails on it and writes `eval/reports/eval_report.md`: match-ranking agreement, possible invented facts, referral-status accuracy and action-item recall. Needs `LLM_*` in `.env`; `--offline` runs the keyword matcher only.
- Details: `eval/README.md`.

## Database
- Create or upgrade: `python scripts/init_db.py` (path from `DATABASE_PATH`, default `data/careerpilot.db`)
- Schema, migrations and data-access functions: see `docs/database.md`
