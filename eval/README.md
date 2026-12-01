# Evaluation harness (task 15)

Fake test data plus a script that runs CareerPilot's AI features on it and
writes a markdown report for the bug-testing slide.

## Data (`eval/data/`, all fake)
- `resumes.json` — 5 resumes (text + the extracted profile the cover-letter step uses).
- `jobs.json` — 10 job postings.
- `expected_matches.json` — each resume's expected top 3 jobs, best first.
- `meetings.json` — 5 meeting notes with the expected referral status
  (task 21 values: none / discussed / offered / requested / submitted)
  and the expected action items (matched by keywords).

## Run
From the repository root, with the virtual environment active:

```
python eval/run_eval.py              # live: uses LLM_* from .env (~70 LLM calls)
python eval/run_eval.py --offline    # no LLM: keyword matcher only
python eval/run_eval.py --quick      # fast check: 2 resumes, 2 meetings (~28 calls)
```

The report is written to `eval/reports/eval_report.md` (`eval_report_quick.md`
with `--quick`, so a quick check never overwrites the slide report; change with `--out`).
The raw AI answers are saved next to it as `eval_report.json`; rebuild the
report from them without calling the AI again (e.g. after changing a check):

```
python eval/run_eval.py --rescore eval/reports/eval_report.json
```

## What it measures
| Stage | App code used | Checks |
|---|---|---|
| Matching | `careerpilot.matching.match_resume_to_job` | top-1 accuracy, overlap with expected top 3, mean reciprocal rank, how many pairs fell back to keywords |
| Cover letters | `careerpilot.cover_letters.build_cover_letter` | invented numbers / names / companies |
| Resume suggestions | `careerpilot.suggestions.generate_improvements` | invented facts (plus the app's own checker count) |
| Meeting summaries | `eval/reference_networking.py` (reference) | referral-status accuracy, action-item recall, invented facts |
| Follow-up emails | `eval/reference_networking.py` (reference) | invented facts |

"Invented facts" = numbers or capitalised names in the output that appear
nowhere in the text the model was given. It ignores ordinary sentence
openers, generic job-search abbreviations (JD, ATS, KPI) and month names
whose abbreviation or date is in the source. The check is literal and
advisory; review each flag.

Meeting summaries and follow-up emails use eval-only reference prompts
because the app does not have those features yet (tasks 21/23). When it
does, switch `run_meetings` in `run_eval.py` to the app's functions and
delete `reference_networking.py`.

## Tests
`pytest tests/test_eval.py` — checks, data integrity, and a full run with a
fake LLM that invents facts on purpose (no network).
