"""Task 15 evaluation harness: scoring checks, fake-data integrity, runner and report.

No network: the live path is exercised with a fake LLM that deliberately
invents facts, so the report's detectors are tested end to end.
"""

import json
import re

import pytest

from careerpilot import cover_letters, matching, suggestions
from eval import checks, reference_networking, run_eval

# --- ranking ------------------------------------------------------------------------


def test_ranking_metrics_perfect_and_partial():
    scores = {"J1": 90, "J2": 80, "J3": 70, "J4": 10}
    perfect = checks.ranking_metrics(scores, ["J1", "J2", "J3"])
    assert perfect["top1_hit"] and perfect["overlap_at_k"] == 1.0 and perfect["reciprocal_rank"] == 1.0

    partial = checks.ranking_metrics(scores, ["J2", "J4", "J1"])
    assert partial["top1_hit"] is False
    assert partial["expected_best_rank"] == 2
    assert partial["reciprocal_rank"] == 0.5
    assert partial["overlap_at_k"] == pytest.approx(2 / 3)


def test_ranking_ties_break_by_job_id():
    assert checks.rank_jobs({"J2": 50, "J1": 50, "J3": 60}) == ["J3", "J1", "J2"]


def test_ranking_needs_data():
    with pytest.raises(ValueError):
        checks.ranking_metrics({}, ["J1"])


def test_summarize_rankings():
    rows = [
        {"top1_hit": True, "overlap_at_k": 1.0, "reciprocal_rank": 1.0},
        {"top1_hit": False, "overlap_at_k": 1 / 3, "reciprocal_rank": 0.5},
    ]
    summary = checks.summarize_rankings(rows)
    assert summary == {"cases": 2, "top1_accuracy": 0.5, "mean_overlap_at_k": pytest.approx(2 / 3), "mrr": 0.75}
    assert checks.summarize_rankings([])["cases"] == 0


# --- invented facts -------------------------------------------------------------------

SOURCE = [
    "Jordan Rivera built 12 Tableau dashboards at Larkspur Retail Group and managed a $50,000 budget.",
    "Data Analyst at Northwind Analytics in Denver. Requirements: SQL and Excel.",
]


def test_grounded_text_has_no_flags():
    text = (
        "Dear Hiring Manager,\n\nI built 12 Tableau dashboards at Larkspur Retail Group and managed a "
        "$50,000 budget. I would love to bring my SQL and Excel skills to Northwind Analytics in Denver.\n\n"
        "Sincerely,\nJordan Rivera"
    )
    assert checks.find_invented_facts(text, SOURCE) == []


def test_invented_numbers_names_and_companies_are_flagged():
    text = "Recently I led a team of 9 at Google, working with Maria Gomez. In my role at Acme Corp I grew sales 42%."
    flags = checks.find_invented_facts(text, SOURCE)
    assert "number '9'" in flags
    assert "number '42%'" in flags
    assert "name 'Google'" in flags
    assert "name 'Maria Gomez'" in flags
    assert "name 'Acme Corp'" in flags
    assert not any("Recently" in f for f in flags)  # ordinary sentence opener, not a name


def test_number_formats_match_the_source():
    assert checks.find_invented_facts("Managed 50,000 dollars and 50000 more.", SOURCE) == []
    assert checks.find_invented_facts("Managed $60,000.", SOURCE) == ["number '$60,000'"]


def test_sentence_start_name_is_flagged_when_used_as_a_name():
    flags = checks.find_invented_facts("Maria said hello. I thanked Maria again.", ["notes about Dana"])
    assert flags == ["name 'Maria'"]


def test_ordinary_sentence_openers_are_not_names():
    text = "Whether or not. Under pressure, yes. Detail the work. Provide numbers. Per our chat, thanks."
    assert checks.find_invented_facts(text, ["notes about Dana"]) == []


def test_sentence_start_acronym_is_still_flagged():
    assert checks.find_invented_facts("DMAIC helped.", ["Lean project"]) == ["name 'DMAIC'"]


def test_spelled_out_acronym_counts_as_present():
    text = "I am a Master of Business Administration candidate."
    assert checks.find_invented_facts(text, ["MBA candidate"]) == []


def test_follow_up_mid_sentence_is_generic():
    assert checks.find_invented_facts("Thanks for the chat — a quick Follow-up note.", ["coffee chat"]) == []


def test_possessive_of_a_known_name_is_fine():
    assert checks.find_invented_facts("I admire Larkspur's data culture.", SOURCE) == []


def test_false_alarms_from_the_first_live_run_stay_quiet():
    """Words the first live report flagged wrongly: openers, jargon, compounds, months, FP&A."""
    source = ["Product role at Tandem Fitness Apps using Scrum. FP&A team. Coffee on Nov 12. The APM's first year."]
    text = (
        "Throughout my career I used Scrum-based sprints. Furthermore, I like FP&A. Beyond that, I learn. "
        "Collaboration matters. Prioritize the JD keywords for ATS. Condense the summary. "
        "Track KPIs. The APM role. Follow-up in November."
    )
    assert checks.find_invented_facts(text, source) == []


def test_unfamiliar_method_is_still_flagged():
    flags = checks.find_invented_facts("Implement DMAIC across the warehouse.", ["Lean process improvement"])
    assert flags == ["name 'DMAIC'"]


def test_month_without_source_date_is_flagged():
    assert checks.find_invented_facts("Thanks for meeting in March.", ["Coffee on Nov 12"]) == ["name 'March'"]


def test_empty_output():
    assert checks.find_invented_facts("", SOURCE) == []


# --- meetings ------------------------------------------------------------------------


def test_referral_accuracy():
    result = checks.referral_accuracy([("offered", "Offered"), ("none", "discussed"), ("submitted", None)])
    assert result == {"cases": 3, "correct": 1, "accuracy": pytest.approx(1 / 3)}


def test_action_item_recall():
    expected = [
        {"description": "Send resume", "keywords": ["resume"]},
        {"description": "Connect with Lena", "keywords": ["lena"]},
    ]
    result = checks.action_item_recall(expected, ["Email Dana the updated Resume by Friday"])
    assert result["found"] == ["Send resume"]
    assert result["missed"] == ["Connect with Lena"]
    assert result["recall"] == 0.5


# --- fake data integrity ----------------------------------------------------------------


@pytest.fixture(scope="module")
def data():
    return run_eval.load_data()


def test_data_has_the_requested_sizes(data):
    assert len(data["resumes"]) == 5
    assert len(data["jobs"]) == 10
    assert len(data["meetings"]) == 5


def test_expected_matches_refer_to_real_jobs(data):
    job_ids = {job["id"] for job in data["jobs"]}
    assert set(data["expected"]) == {r["id"] for r in data["resumes"]}
    for ranking in data["expected"].values():
        assert len(ranking) == 3 and len(set(ranking)) == 3
        assert set(ranking) <= job_ids


def test_meeting_expectations_are_valid(data):
    statuses = [m["expected_referral_status"] for m in data["meetings"]]
    assert set(statuses) == set(checks.REFERRAL_STATUSES)  # every status covered once
    for meeting in data["meetings"]:
        for item in meeting["expected_action_items"]:
            for keyword in item["keywords"]:  # each expected item is really in the notes
                assert keyword.lower() in meeting["notes"].lower()


def test_data_is_fake(data):
    emails = re.findall(r"[\w.]+@[\w.]+", json.dumps(data))
    assert emails and all(e.endswith("@example.com") for e in emails)


# --- runner with a fake LLM ---------------------------------------------------------------


class FakeLLM:
    """Answers each feature's prompt with canned JSON; some answers invent facts on purpose."""

    configured = True
    model = "fake-model"

    def __init__(self):
        self.calls = 0

    def complete_json(self, messages, *, max_tokens=4096):
        self.calls += 1
        system, user = messages[0]["content"], messages[1]["content"]
        if system == matching.MATCH_SYSTEM_PROMPT:
            score = 90 if "Data Analyst" in user and "Jordan Rivera" in user else 40
            return json.dumps({"score": score, "matched_skills": [], "missing_skills": [], "explanation": "ok"})
        if system == cover_letters.COVER_LETTER_SYSTEM_PROMPT:
            return json.dumps({"letter": "Dear Hiring Manager, at Google I grew revenue 42%. Sincerely", "used_resume_items": []})
        if system == suggestions.SUGGESTION_SYSTEM_PROMPT:
            return json.dumps({"bullet_rewrites": [{"original": "x", "rewritten": "Led 7 projects at Initech", "note": ""}],
                               "reordering_advice": [], "stated_keywords": [], "gaps": [], "summary": ""})
        if system == reference_networking.SUMMARY_SYSTEM_PROMPT:
            return json.dumps({"summary": "A helpful chat.", "referral_status": "offered",
                               "action_items": ["Send a thank-you note", "Send the updated resume"]})
        if system == reference_networking.EMAIL_SYSTEM_PROMPT:
            return json.dumps({"subject": "Thank you", "body": "Hi, great to meet you. I spoke with Maria yesterday."})
        raise AssertionError(f"unexpected prompt: {system[:60]}")


def test_offline_run_skips_generation(data):
    results = run_eval.run(None, data, mode="offline", model=None)
    assert results["matching"]["sources"] == {"llm": 0, "deterministic": 50}
    assert "cover_letters" not in results and "meetings" not in results
    report = run_eval.build_report(results)
    assert "Mode: **offline**" in report
    assert report.count("Skipped — needs the LLM") == 3


def test_live_run_with_fake_llm_reports_invented_facts(data):
    llm = FakeLLM()
    results = run_eval.run(llm, data, mode="live", model="fake-model")
    assert results["matching"]["sources"]["llm"] == 50
    assert llm.calls == 50 + 5 + 5 + 5 * 2  # match pairs + letters + suggestion sets + summary/email per meeting

    letter_flags = results["cover_letters"][0]["flags"]
    assert "name 'Google'" in letter_flags and "number '42%'" in letter_flags
    assert "name 'Initech'" in results["suggestions"][0]["flags"]

    meetings = results["meetings"]
    assert meetings["referral"]["correct"] == 1  # the fake always answers "offered"
    assert "name 'Maria'" in meetings["rows"][0]["email_flags"]

    report = run_eval.build_report(results)
    assert "Mode: **live**" in report
    assert "Referral status accuracy (reference) | 20% (1/5)" in report
    assert "Google" in report and "⚠️" in report


def test_stage_errors_are_reported_not_raised(data):
    class Broken(FakeLLM):
        def complete_json(self, messages, *, max_tokens=4096):
            if messages[0]["content"] == cover_letters.COVER_LETTER_SYSTEM_PROMPT:
                raise RuntimeError("server down")
            return super().complete_json(messages, max_tokens=max_tokens)

    rows = run_eval.run_cover_letters(Broken(), data)
    assert all("server down" in row["error"] for row in rows)
    assert all("letter" not in row for row in rows)
    assert "error — " in run_eval._flags_cell(rows[0])


def test_failed_generations_get_a_headline_row(data):
    class Broken(FakeLLM):
        def complete_json(self, messages, *, max_tokens=4096):
            if messages[0]["content"] == suggestions.SUGGESTION_SYSTEM_PROMPT:
                return ""  # what the real model sometimes returned
            return super().complete_json(messages, max_tokens=max_tokens)

    report = run_eval.build_report(run_eval.run(Broken(), data, mode="live", model="fake"))
    assert "| AI generations that failed after the retry | 5 of 15 | 0 | ⚠️ |" in report


def test_rescore_rebuilds_the_report_without_ai(tmp_path, data):
    results = run_eval.run(FakeLLM(), data, mode="live", model="fake-model")
    saved = tmp_path / "eval_report.json"
    saved.write_text(json.dumps(results))
    out = tmp_path / "rescored.md"
    assert run_eval.main(["--rescore", str(saved), "--out", str(out)]) == 0
    text = out.read_text()
    assert "Mode: **live**" in text and "name 'Google'" in text


def test_main_offline_writes_report(tmp_path):
    out = tmp_path / "report.md"
    assert run_eval.main(["--offline", "--out", str(out)]) == 0
    text = out.read_text()
    assert text.startswith("# CareerPilot — AI evaluation report")
    assert "Match ranking agreement" in text
    raw = json.loads(out.with_suffix(".json").read_text())  # raw answers saved for --rescore
    assert len(raw["matching"]["per_resume"]) == 5


def test_main_without_llm_config_falls_back_to_offline(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # no .env here
    out = tmp_path / "report.md"
    assert run_eval.main(["--out", str(out)]) == 0
    assert "LLM not configured" in out.read_text()


def test_quick_subset_keeps_all_jobs(data):
    quick = run_eval.quick_subset(data)
    assert [r["id"] for r in quick["resumes"]] == ["R1", "R2"]
    assert set(quick["expected"]) == {"R1", "R2"}
    assert len(quick["meetings"]) == 2
    assert len(quick["jobs"]) == 10


def test_quick_live_run_makes_fewer_calls(data):
    llm = FakeLLM()
    run_eval.run(llm, run_eval.quick_subset(data), mode="live", model="fake")
    assert llm.calls == 2 * 10 + 2 + 2 + 2 * 2  # 28 instead of 70


def test_main_quick_writes_its_own_report(tmp_path, monkeypatch):
    monkeypatch.setattr(run_eval, "QUICK_OUT", tmp_path / "quick.md")
    assert run_eval.main(["--quick", "--offline"]) == 0
    text = (tmp_path / "quick.md").read_text()
    assert "Quick run: 2 of 5 resumes" in text
    assert "(2 resumes)" in text
    assert json.loads((tmp_path / "quick.json").read_text())["meta"]["quick"] is True
