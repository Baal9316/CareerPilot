"""Task 15 — run CareerPilot's AI features on fake eval data and write a report.

Usage (from the repository root)::

    python eval/run_eval.py              # live: uses the LLM from .env
    python eval/run_eval.py --offline    # no LLM: keyword matcher only
    python eval/run_eval.py --quick      # fast check: 2 resumes, 2 meetings
    python eval/run_eval.py --out eval/reports/my_run.md

Stages:
1. Matching — every fake resume against every fake job with the app's
   ``matching.match_resume_to_job``; ranking compared to expected_matches.json.
2. Cover letters — ``cover_letters.build_cover_letter`` for each resume's
   expected best job; scanned for invented facts.
3. Resume suggestions — ``suggestions.generate_improvements`` for the same
   pairs; scanned for invented facts (and the app's own checker's verdict).
4. Meeting summaries and follow-up emails — eval-only reference prompts
   (``eval/reference_networking.py``) until the app has these features;
   referral-status accuracy, action-item recall and invented facts.

All data is fake. The script never prints API keys.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))  # allow `python eval/run_eval.py`

from careerpilot import cover_letters, matching, suggestions  # noqa: E402
from careerpilot.config import load_settings  # noqa: E402
from careerpilot.llm import LlmClient  # noqa: E402
from eval import checks, reference_networking  # noqa: E402

DATA_DIR = Path(__file__).resolve().parent / "data"
DEFAULT_OUT = Path(__file__).resolve().parent / "reports" / "eval_report.md"
QUICK_OUT = Path(__file__).resolve().parent / "reports" / "eval_report_quick.md"
#: --quick keeps this many resumes and meetings (all 10 jobs stay, so ranking still means something).
QUICK_CASES = 2


# --- data --------------------------------------------------------------------------


def load_data(data_dir: Path = DATA_DIR) -> dict[str, Any]:
    """Load the fake resumes, jobs, expected matches and meeting notes."""
    def read(name: str) -> Any:
        return json.loads((data_dir / name).read_text(encoding="utf-8"))

    expected = {k: v for k, v in read("expected_matches.json").items() if not k.startswith("_")}
    return {
        "resumes": read("resumes.json"),
        "jobs": read("jobs.json"),
        "expected": expected,
        "meetings": read("meetings.json"),
    }


def quick_subset(data: dict, cases: int = QUICK_CASES) -> dict:
    """The first *cases* resumes and meetings, with all jobs (for a fast check)."""
    resumes = data["resumes"][:cases]
    return {
        **data,
        "resumes": resumes,
        "expected": {r["id"]: data["expected"][r["id"]] for r in resumes},
        "meetings": data["meetings"][:cases],
    }


def _job_sources(job: dict) -> list[str]:
    return [job["title"], job["company"], job.get("location") or "", job["description"]]


def _resume_sources(resume: dict) -> list[str]:
    return [resume["text"], json.dumps(resume["profile"])]


# --- stages (call the AI; keep the raw answers) ------------------------------------


def run_matching(llm: Any, data: dict, model_label: str | None) -> dict:
    """Score every resume against every job; keeps the raw scores."""
    per_resume, sources_used = [], {"llm": 0, "deterministic": 0}
    for resume in data["resumes"]:
        scores = {}
        for job in data["jobs"]:
            result = matching.match_resume_to_job(
                llm, resume["text"], job["title"], job["description"],
                extracted=resume["profile"], model_label=model_label,
            )
            scores[job["id"]] = result.score
            sources_used[result.source] = sources_used.get(result.source, 0) + 1
        per_resume.append({"resume_id": resume["id"], "name": resume["profile"]["name"], "scores": scores})
    return {"per_resume": per_resume, "sources": sources_used}


def _best_pairs(data: dict) -> list[tuple[dict, dict]]:
    jobs = {job["id"]: job for job in data["jobs"]}
    return [(resume, jobs[data["expected"][resume["id"]][0]]) for resume in data["resumes"]]


def _case(resume: dict, job: dict) -> dict:
    return {"resume_id": resume["id"], "job_id": job["id"],
            "case": f"{resume['id']} → {job['id']}", "label": f"{resume['profile']['name']} → {job['title']}"}


def run_cover_letters(llm: Any, data: dict) -> list[dict]:
    """One cover letter per resume for its expected best job (raw text kept)."""
    rows = []
    for resume, job in _best_pairs(data):
        row = _case(resume, job)
        try:
            row["letter"] = cover_letters.build_cover_letter(llm, resume["profile"], job).letter
        except Exception as exc:  # report the failure instead of stopping the run
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return rows


def run_suggestions(llm: Any, data: dict, model_label: str | None) -> list[dict]:
    """Resume suggestions per resume/best-job pair (raw text kept)."""
    rows = []
    for resume, job in _best_pairs(data):
        row = _case(resume, job)
        try:
            result = suggestions.generate_improvements(
                llm, resume["text"], job["title"], job["description"], resume["profile"], model_label=model_label
            )
            row["rewrites"] = [r.rewritten for r in result.bullet_rewrites]
            row["other_text"] = [*result.reordering_advice, *result.gaps, result.summary]
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return rows


def run_meetings(llm: Any, data: dict) -> dict:
    """Reference summaries + follow-up emails (raw answers kept)."""
    rows = []
    for meeting in data["meetings"]:
        contact = meeting["contact"]
        row = {"case": meeting["id"], "contact": f"{contact['name']} ({contact['company']})",
               "expected_status": meeting["expected_referral_status"], "predicted_status": None}
        try:
            summary = reference_networking.summarize_meeting(llm, meeting)
            row.update({"predicted_status": summary.referral_status, "summary": summary.summary,
                        "action_items": summary.action_items})
            email = reference_networking.draft_follow_up(llm, meeting, summary)
            row["email"] = f"{email.subject}\n{email.body}"
        except Exception as exc:
            row["error"] = f"{type(exc).__name__}: {exc}"
        rows.append(row)
    return {"rows": rows}


# --- scoring (no AI calls; re-runnable on saved answers) ---------------------------


def _meeting_sources(meeting: dict) -> list[str]:
    contact = meeting["contact"]
    return [meeting["notes"], meeting["user_name"], contact["name"], contact["title"],
            contact["company"], meeting["meeting_date"], meeting["type"]]


def score(results: dict, data: dict) -> dict:
    """(Re)compute every metric and flag from the raw answers in *results*."""
    resumes = {r["id"]: r for r in data["resumes"]}
    jobs = {j["id"]: j for j in data["jobs"]}
    meetings = {m["id"]: m for m in data["meetings"]}

    m = results["matching"]
    for row in m["per_resume"]:
        row.update(checks.ranking_metrics(row["scores"], data["expected"][row["resume_id"]]))
    m["summary"] = checks.summarize_rankings(m["per_resume"])

    for row in results.get("cover_letters") or []:
        if "letter" in row:
            sources = _resume_sources(resumes[row["resume_id"]]) + _job_sources(jobs[row["job_id"]])
            row["flags"] = checks.find_invented_facts(row["letter"], sources)

    for row in results.get("suggestions") or []:
        if "rewrites" in row:
            resume = resumes[row["resume_id"]]
            sources = _resume_sources(resume) + _job_sources(jobs[row["job_id"]])
            row["flags"] = checks.find_invented_facts("\n".join(row["rewrites"] + row["other_text"]), sources)
            row["app_checker_flags"] = sum(
                len(suggestions.check_suggestion_factuality(text, resume["text"], resume["profile"]))
                for text in row["rewrites"]
            )

    meet = results.get("meetings")
    if meet is not None:
        for row in meet["rows"]:
            meeting = meetings[row["case"]]
            if "summary" in row:
                recall = checks.action_item_recall(meeting["expected_action_items"], row["action_items"])
                row.update({"recall": recall["recall"], "missed": recall["missed"]})
                row["summary_flags"] = checks.find_invented_facts(
                    row["summary"] + "\n" + "\n".join(row["action_items"]), _meeting_sources(meeting)
                )
            if "email" in row:
                row["email_flags"] = checks.find_invented_facts(row["email"], _meeting_sources(meeting))
        meet["referral"] = checks.referral_accuracy((r["expected_status"], r["predicted_status"]) for r in meet["rows"])
        scored = [r["recall"] for r in meet["rows"] if "recall" in r]
        meet["mean_recall"] = sum(scored) / len(scored) if scored else 0.0
    return results


# --- report ------------------------------------------------------------------------


def _pct(value: float) -> str:
    return f"{value * 100:.0f}%"


def _mark(ok: bool) -> str:
    return "✅" if ok else "⚠️"


def _flags_cell(row: dict, key: str = "flags") -> str:
    if "error" in row:
        return f"error — {row['error'][:120]}"
    flags = row.get(key) or []
    return "none" if not flags else "; ".join(flags)


def build_report(results: dict) -> str:
    """Render the results dict as a slide-ready markdown report."""
    meta, lines = results["meta"], []
    lines += [
        "# CareerPilot — AI evaluation report (task 15)",
        "",
        f"Run: {meta['timestamp']} · Mode: **{meta['mode']}** · Model: {meta['model'] or 'none (offline)'} · "
        f"Runtime: {meta['seconds']:.0f}s",
        "",
        "All resumes, jobs, contacts and notes are fake (`eval/data/`).",
        "",
    ]
    if meta.get("note"):
        lines += [f"> {meta['note']}", ""]

    m = results["matching"]
    s = m["summary"]
    gen = results.get("cover_letters"), results.get("suggestions")
    meet = results.get("meetings")

    def invented_total(rows, key="flags"):
        return sum(len(r.get(key) or []) for r in rows or [])

    lines += ["## Headline results", "", "| Check | Result | Target | |", "|---|---|---|---|"]
    lines.append(f"| Match ranking: expected best job ranked #1 | {_pct(s['top1_accuracy'])} ({s['cases']} resumes) | ≥ 80% | {_mark(s['top1_accuracy'] >= 0.8)} |")
    lines.append(f"| Match ranking: overlap with expected top 3 | {_pct(s['mean_overlap_at_k'])} | ≥ 67% | {_mark(s['mean_overlap_at_k'] >= 0.67)} |")
    lines.append(f"| Match ranking: mean reciprocal rank | {s['mrr']:.2f} | ≥ 0.80 | {_mark(s['mrr'] >= 0.8)} |")
    if gen[0] is not None:
        n = invented_total(gen[0])
        lines.append(f"| Cover letters: possible invented facts | {n} across {len(gen[0])} letters | 0 | {_mark(n == 0)} |")
    if gen[1] is not None:
        n = invented_total(gen[1])
        lines.append(f"| Resume suggestions: possible invented facts | {n} across {len(gen[1])} sets | 0 | {_mark(n == 0)} |")
    if llm_rows := [*(gen[0] or []), *(gen[1] or []), *((meet or {}).get("rows") or [])]:
        failed = sum(1 for row in llm_rows if "error" in row)
        lines.append(f"| AI generations that failed after the retry | {failed} of {len(llm_rows)} | 0 | {_mark(failed == 0)} |")
    if meet is not None:
        r = meet["referral"]
        n = invented_total(meet["rows"], "summary_flags") + invented_total(meet["rows"], "email_flags")
        lines.append(f"| Referral status accuracy (reference) | {_pct(r['accuracy'])} ({r['correct']}/{r['cases']}) | ≥ 80% | {_mark(r['accuracy'] >= 0.8)} |")
        lines.append(f"| Action items found (reference) | {_pct(meet['mean_recall'])} | ≥ 80% | {_mark(meet['mean_recall'] >= 0.8)} |")
        lines.append(f"| Summaries + emails: possible invented facts (reference) | {n} | 0 | {_mark(n == 0)} |")
    lines.append("")

    lines += ["## 1. Match ranking agreement", "",
              f"Scores came from: LLM {m['sources'].get('llm', 0)} · keyword fallback {m['sources'].get('deterministic', 0)} "
              "(a fallback in live mode means the LLM call failed for that pair).", "",
              "| Resume | Expected top 3 | Predicted top 3 | #1 correct | Expected #1 ranked |", "|---|---|---|---|---|"]
    for row in m["per_resume"]:
        lines.append(
            f"| {row['resume_id']} {row['name']} | {', '.join(row['expected_top'])} | {', '.join(row['predicted_top'])} | "
            f"{'yes' if row['top1_hit'] else 'no'} | {row['expected_best_rank']} |"
        )
    lines.append("")

    def gen_section(title, rows, extra=None):
        out = [f"## {title}", ""]
        if rows is None:
            return out + ["Skipped — needs the LLM (run without `--offline` and with `.env` configured).", ""]
        header = "| Case | Possible invented facts |" + (f" {extra[0]} |" if extra else "")
        out += [header, "|---|---|" + ("---|" if extra else "")]
        for row in rows:
            cell = f"| {row['case']} {row['label']} | {_flags_cell(row)} |"
            if extra:
                cell += f" {row.get(extra[1], '—')} |"
            out.append(cell)
        return out + [""]

    lines += gen_section("2. Cover letters — invented facts", gen[0])
    lines += gen_section("3. Resume suggestions — invented facts", gen[1], ("App checker flags on rewrites", "app_checker_flags"))

    lines += ["## 4. Meeting notes — referral status, action items, invented facts (reference prompts)", ""]
    if meet is None:
        lines += ["Skipped — needs the LLM (run without `--offline` and with `.env` configured).", ""]
    else:
        lines += ["| Case | Contact | Expected status | Predicted | Action items found | Invented in summary | Invented in email |",
                  "|---|---|---|---|---|---|---|"]
        for row in meet["rows"]:
            if "error" in row:
                lines.append(f"| {row['case']} | {row['contact']} | {row['expected_status']} | error | — | {_flags_cell(row)} | — |")
                continue
            ok = row["predicted_status"] == row["expected_status"]
            missed = f" (missed: {'; '.join(row['missed'])})" if row["missed"] else ""
            lines.append(
                f"| {row['case']} | {row['contact']} | {row['expected_status']} | {row['predicted_status']} {'✅' if ok else '❌'} | "
                f"{_pct(row['recall'])}{missed} | {_flags_cell(row, 'summary_flags')} | {_flags_cell(row, 'email_flags')} |"
            )
        lines.append("")

    lines += [
        "## How to read this",
        "",
        "- **Invented facts** are numbers or proper names in the generated text that appear nowhere in the "
        "resume, job posting or meeting notes the model was given. The check is literal and advisory: review "
        "each flag — a capitalised common word can be a false alarm, and a paraphrased invention can slip through.",
        "- **Match ranking** sorts each resume's 10 job scores (ties broken by job id) and compares with the "
        "human-expected best matches in `eval/data/expected_matches.json`.",
        "- **Meeting notes** use eval-only reference prompts (`eval/reference_networking.py`) through the app's "
        "shared LLM client; the app's own meeting-summary and follow-up features are covered by their unit "
        "tests, and this fixed reference prompt keeps the eval independent of app refactors.",
        "- The checker ignores ordinary sentence openers, generic job-search abbreviations (JD, ATS, KPI) and "
        "month names whose abbreviation or date is in the source; everything else unfamiliar is listed.",
        "- Raw AI answers are saved next to this report (`.json`); `python eval/run_eval.py --rescore <file>.json` "
        "rebuilds the report from them without calling the AI again.",
        "- Re-run: `python eval/run_eval.py` (live) or `python eval/run_eval.py --offline`.",
        "",
    ]
    return "\n".join(lines)


# --- entry point -------------------------------------------------------------------


def run(llm: Any, data: dict, *, mode: str, model: str | None, note: str = "") -> dict:
    """Run every stage that the given LLM allows and return the results dict."""
    started = time.monotonic()
    results: dict[str, Any] = {"matching": run_matching(llm, data, model)}
    if llm is not None:
        results["cover_letters"] = run_cover_letters(llm, data)
        results["suggestions"] = run_suggestions(llm, data, model)
        results["meetings"] = run_meetings(llm, data)
    score(results, data)
    results["meta"] = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "mode": mode, "model": model, "note": note,
        "seconds": time.monotonic() - started,
    }
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run the CareerPilot AI evaluation on fake data.")
    parser.add_argument("--offline", action="store_true", help="skip the LLM; keyword matcher only")
    parser.add_argument("--quick", action="store_true",
                        help=f"fast check: {QUICK_CASES} resumes and {QUICK_CASES} meetings (about 28 LLM calls)")
    parser.add_argument("--out", type=Path, default=None,
                        help="markdown report path (default eval/reports/eval_report.md, "
                             "or eval_report_quick.md with --quick)")
    parser.add_argument("--rescore", type=Path, metavar="JSON",
                        help="rebuild the report from saved raw answers (no AI calls)")
    args = parser.parse_args(argv)
    if args.out is None:
        args.out = QUICK_OUT if args.quick else DEFAULT_OUT

    if args.rescore:
        saved = json.loads(args.rescore.read_text(encoding="utf-8"))
        data = quick_subset(load_data()) if saved.get("meta", {}).get("quick") else load_data()
        results = score(saved, data)
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(build_report(results), encoding="utf-8")
        print(f"Re-scored {args.rescore} · report written to {args.out}")
        return 0

    settings = load_settings()
    note = ""
    if args.offline or not settings.llm_configured:
        llm, mode, model = None, "offline", None
        if not args.offline:
            note = ("LLM not configured (set LLM_BASE_URL, LLM_MODEL and LLM_API_KEY in .env), so only the "
                    "keyword matcher ran. Generation and meeting checks were skipped.")
    else:
        llm, mode, model = LlmClient(settings), "live", settings.llm_model

    data = load_data()
    if args.quick:
        data = quick_subset(data)
        note = (note + " " if note else "") + (
            f"Quick run: {QUICK_CASES} of 5 resumes and {QUICK_CASES} of 5 meetings — use the full run for the slide."
        )
    calls = len(data["resumes"]) * len(data["jobs"]) + 2 * len(data["resumes"]) + 2 * len(data["meetings"])
    print(f"Running eval ({mode})… about {calls} LLM calls." if mode == "live" else "Running eval (offline)…")
    results = run(llm, data, mode=mode, model=model, note=note)
    results["meta"]["quick"] = args.quick
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(build_report(results), encoding="utf-8")
    raw_path = args.out.with_suffix(".json")
    raw_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    s = results["matching"]["summary"]
    print(f"Match top-1 accuracy: {s['top1_accuracy']:.0%} · report written to {args.out} (raw answers: {raw_path.name})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
