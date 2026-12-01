# CareerPilot bug log

Each entry: what broke, why, and how it was fixed — the record behind the
bug-testing slide. Format follows the course brief (tasks 16/17).

| Date | Bug | Cause | Fix | Status |
|---|---|---|---|---|
| 2026-12-01 | Jobs page hid the real fallback reason: when Adzuna keys are set but the API fails, the page showed a generic "curated sample postings" info instead of the module's failure notice | `_load_jobs` returned `(jobs, source, roles)` and discarded `JobFetchResult.notice`; the page rendered a static string | `_load_jobs` now returns `result.notice` and the page surfaces it (`st.info(notice)`), so an API failure explains itself | ✅ fixed (T17, test `test_jobs_page_shows_the_module_notice_on_fallback`) |
| 2026-12-01 | Eval report claimed meeting-summary and follow-up features "are not built yet" — stale after tasks 24/25 landed | `eval/run_eval.py` template text predated the networking features | Report text now states the app's features have their own tests and the eval uses a fixed reference prompt | ✅ fixed (T17) |
| 2026-12-01 | Injected "instructions" in meeting notes could not force a referral status or a referral claim in a draft: status is overridden to `none` and a claiming draft is refused — cross-checked with an injection that avoids all referral vocabulary | Deterministic guards run on the model's output, so prompt-embedded instructions cannot bypass them | No code bug — added regression tests asserting both paths (`test_delivery_safety.py`) | ✅ verified (T17) |
| 2026-11-19 | "Select this job" button on the Jobs page rendered but did nothing | Button had no handler; nothing called `state.set_selected_job` | Wired `on_click=state.set_selected_job` and covered with an AppTest (`tests/test_jobs_page.py`) | ✅ fixed (found in T09 review; fixed by the team before T17) |
| 2026-11-22 | Networking page was briefly broken on main: the contact-import page referenced repository helpers that PR #39 forgot to commit | #39's build was merged before its repository changes | Hotfix #41 committed the helpers | ✅ fixed |
| — | `tests/test_db.py::test_db_path_default` fails on Windows only (`data\…` vs `data/…`) | Test asserts a hardcoded `/` separator; `Path` yields `\` on Windows | Not fixed — pre-existing, green on mac/Linux; one-line `os.sep`-safe assertion suggested | ⏳ open (known) |
| — | Jobs page refetches the job source on every rerun once Adzuna keys are configured (each widget interaction = one API call) | `_load_jobs` eagerly calls `fetch_and_store_jobs` per rerun; no session cache | Not fixed — tracked as a rate-limit risk for demos; a session-level fetch cache is planned | ⏳ open (known) |
| — | Contact details and meeting notes are never written to logs | No logging is configured in the app; LLM prompts are built in-memory | Verified by `test_meeting_notes_never_appear_in_logs` (caplog) | ✅ verified (T17) |

## How to record a new bug
Copy the row template, fill in date/bug/cause/fix/status, and link any
regression test added with the fix. Update this file during task 17 and the
final delivery pass (task 20).
