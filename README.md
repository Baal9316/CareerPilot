# CareerPilot

AI-powered job search assistant — MBAX 6418 final project (CU Boulder, Leeds School of Business).

Status: project setup in progress.

## Overview & problem

Finding a job is time-consuming, especially for college students and recent graduates. Applicants spend hours searching different websites, reviewing job descriptions, comparing qualifications, and customizing resumes and cover letters — and may apply for positions without fully understanding whether their skills match the employer's requirements.

Existing job platforms provide search filters and recommendations, but applicants still have to evaluate opportunities manually. CareerPilot addresses this by using generative AI to help job seekers discover relevant opportunities, evaluate their qualifications, and prepare application materials — reducing repetitive work while letting users review and approve everything the AI produces.

CareerPilot analyzes each user's resume and preferences (job title, location, experience level, work arrangement), identifies relevant positions, and provides personalized recommendations with clear explanations of why a position matches, what skills are missing, and how to improve.

## Core features

1. **AI Resume Analysis** — Users upload a PDF or Word resume. An LLM extracts education, experience, technical skills, and qualifications.
2. **Job Discovery** — The application retrieves job descriptions from a supported job-listing API or dataset and filters opportunities based on user preferences.
3. **Intelligent Job Matching** — GenAI compares the user's resume against job requirements, generates an explainable compatibility score, and identifies matching qualifications and missing skills. Scores are advisory estimates, not predictions of hiring outcomes.
4. **Personalized Application Assistant** — The LLM generates tailored resume suggestions and cover letter drafts based on the user's actual experience and the selected job description.
5. **AI Career Chatbot** — Users can ask questions such as "Why is this job a good match?" or "What qualifications am I missing?" The chatbot uses the resume and job description to provide contextual answers.
6. **Application Tracking Dashboard** — Users can save job opportunities, update application statuses, and review previous recommendations.

## How GenAI is used

CareerPilot uses LLM-based text analysis and generation for resume parsing and structuring, resume-to-job matching with explanations, cover letter and resume-suggestion drafting, and the contextual career chatbot. We may also implement retrieval-augmented generation (RAG) to ground responses in uploaded resumes and job descriptions, reducing unsupported recommendations. All matching scores and generated materials are advisory: users review and approve them before use.

## Tech stack

| Component | Technology |
| --- | --- |
| Web interface | Streamlit |
| Backend | Python |
| Database | SQLite |
| Resume parsing | dots.mocr @9005 (class endpoint), with PyMuPDF / python-docx text extraction as fallback |
| LLM (resume analysis, matching, drafting, chat) | Qwen3.6-35B-A3B @9001 (OpenAI-compatible /v1) |
| Grounding / RAG (optional) | Nemotron embeddings @9002 + Qwen3-VL reranker @9004 |
| Job listings | Adzuna API, with a curated sample-jobs dataset fallback |
| Development & version control | Git and GitHub |
| AI coding agent | Hermes Agent (Nous Research) with DeepSeek-V4-Flash-0731 on class endpoint 9000 — used only for development, never called by the app |

## Planned repository layout

```
app.py            Streamlit entry point
pages/            Streamlit pages
careerpilot/      core package (config, db, parsing, matching, llm, ...)
scripts/          utility scripts
tests/            pytest tests
data/sample_jobs/ curated sample job descriptions
requirements.txt, .env.example
```

## Team workflow

- One GitHub issue per tracker task.
- Each task is done on its own branch: `tNN-short-name` (e.g. `t03-env-setup`).
- Branch → commit(s) → push → pull request → teammate review → merge.
- No direct pushes to `main` (the initial bootstrap commit is the only exception).
- The PR author does not merge their own PR; a teammate reviews and approves.

## API key policy

- No API keys, tokens, or passwords in any tracked file, commit message, or PR body.
- Local secrets (e.g. class endpoint credentials) live only in a gitignored `.env` file — see `.env.example` (added in T03) for the required variable names.
- Any non-class API key (e.g. Adzuna) is provided to the instructor via Canvas and is never stored in the repository.

## Team & tasks

All 20 tasks from the project tracker (`CareerPilot_Equal_Team_Task_Tracker.xlsx`), with owners and status.

| # | Task | Owner | Status |
| --- | --- | --- | --- |
| 01 | Setup — Review proposal feedback and confirm MVP scope | Member 1 | Not started |
| 02 | Setup — Create GitHub repo, branches, README and issue board | Member 2 | In review (PR #1) |
| 03 | Setup — Configure Python environment, dependencies and secrets example | Member 3 | Not started |
| 04 | Setup — Design Streamlit pages and user navigation | Member 4 | Not started |
| 05 | Setup — Design SQLite schema for profiles, jobs and applications | Member 5 | Not started |
| 06 | Build — Implement PDF and DOCX resume upload and text extraction | Member 1 | Not started |
| 07 | Build — Integrate job API or curated sample job descriptions | Member 2 | Not started |
| 08 | Build — Extract structured skills, education and experience with LLM | Member 3 | Not started |
| 09 | Build — Implement job search filters and results interface | Member 4 | Not started |
| 10 | Build — Create save-job and application-status tracker | Member 5 | Not started |
| 11 | GenAI — Implement resume-to-job matching and explanations | Member 1 | Not started |
| 12 | GenAI — Generate tailored cover letter drafts grounded in resume | Member 2 | Not started |
| 13 | GenAI — Generate truthful tailored resume improvement suggestions | Member 3 | Not started |
| 14 | GenAI — Build contextual career Q&A chat interface | Member 4 | Not started |
| 15 | GenAI — Create evaluation cases for match quality and AI factuality | Member 5 | Not started |
| 16 | Delivery — Test upload, matching and error handling; fix issues | Member 1 | Not started |
| 17 | Delivery — Test job data, drafting and safety checks; fix issues | Member 2 | Not started |
| 18 | Delivery — Document models, APIs, setup and reproducible run instructions | Member 3 | Not started |
| 19 | Delivery — Prepare slide deck, architecture and app demo walkthrough | Member 4 | Not started |
| 20 | Delivery — Coordinate presentation, contribution notes and final submission checks | Member 5 | Not started |

## Getting started

Setup instructions will be added in T03/T18.
