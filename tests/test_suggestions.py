"""T13 — resume improvement suggestions + the factuality check.

The factuality check is deterministic and is the core of this task's spec:
any number, employer or tool in a suggestion that does NOT appear in the
resume text is flagged (advisory — the user decides). The LLM path is
faked; tests pin validation, the one-retry rule, and prompt hygiene.
"""

from __future__ import annotations

import json
from collections import deque

import pytest

from careerpilot.llm import LlmError
from careerpilot.suggestions import (
    SuggestionsError,
    build_suggestion_messages,
    check_suggestion_factuality,
    generate_improvements,
)

RESUME = """Jane Doe
Data Analyst | SQL, Python, Tableau
jane.doe@example.com

EXPERIENCE
Acme Corp, Data Analyst, 2022-2024
- Built Tableau dashboards for 15 marketing managers
- Wrote SQL for ETL pipelines used daily by 4 teams

EDUCATION
CU Boulder, BS Data Science, 2018-2022
"""

PROFILE = {
    "name": "Jane Doe",
    "headline": "Data Analyst | SQL, Python, Tableau",
    "contacts": {},
    "summary": "Analyst with 3 years of experience in marketing analytics.",
    "skills": ["SQL", "Python", "Tableau"],
    "open_to_roles": [],
    "education": [
        {"school": "CU Boulder", "degree": "BS Data Science", "dates": "2018-2022", "source": "resume"}
    ],
    "experience": [
        {
            "employer": "Acme Corp",
            "title": "Data Analyst",
            "dates": "2022-2024",
            "bullets": ["Built Tableau dashboards", "Wrote SQL for ETL pipelines"],
            "source": "resume",
        }
    ],
}

GOOD_SET = json.dumps(
    {
        "bullet_rewrites": [
            {
                "original": "Built Tableau dashboards for 15 marketing managers",
                "rewritten": "Designed Tableau dashboards adopted by 15 marketing managers",
                "note": "Uses the posting's word 'designed'.",
            }
        ],
        "reordering_advice": ["Move the SQL ETL bullet above the dashboards bullet."],
        "stated_keywords": ["dashboarding", "ETL"],
        "gaps": ["dbt (add only if true for you)"],
        "summary": "Strengthen the dashboards bullet with the posting's language.",
    }
)


class FakeLlm:
    model = "fake-model"

    def __init__(self, *responses: str):
        self.responses = deque(responses)
        self.calls: list[list[dict]] = []

    def complete_json(self, messages, *, max_tokens=4096):
        self.calls.append(list(messages))
        if not self.responses:
            raise LlmError("FakeLlm has no more canned responses")
        return self.responses.popleft()


# --- factuality check ----------------------------------------------------------


def test_factuality_flags_invented_number():
    flags = check_suggestion_factuality(
        "Cut reporting time by 40% with automation.", RESUME, PROFILE
    )
    assert any("40%" in flag for flag in flags)


def test_factuality_accepts_number_from_resume():
    flags = check_suggestion_factuality(
        "Maintained dashboards used by 15 managers.", RESUME, PROFILE
    )
    assert not any("15" in flag for flag in flags)


def test_factuality_flags_invented_company():
    flags = check_suggestion_factuality(
        "Delivered insights at Globex Corporation.", RESUME, PROFILE
    )
    assert any("Globex" in flag for flag in flags)


def test_factuality_accepts_resume_employer_and_skill():
    flags = check_suggestion_factuality(
        "Built Tableau dashboards and wrote SQL at Acme Corp.", RESUME, PROFILE
    )
    assert flags == []


def test_factuality_accepts_skill_from_profile_when_resume_omits_token():
    """A skill the profile knows but that is not literally capitalized in the
    resume is still part of the candidate's own vocabulary."""
    flags = check_suggestion_factuality(
        "Used Python for ad-hoc analysis.", RESUME, PROFILE
    )
    assert flags == []


def test_factuality_clean_text_returns_empty():
    assert check_suggestion_factuality("", RESUME, PROFILE) == []
    assert check_suggestion_factuality("No claims here.", RESUME, PROFILE) == []


def test_factuality_ignores_sentence_start_verbs():
    """Past-tense action verbs that begin a rewrite ('Developed…',
    'Generated…') are verbs, not employers/tools — no flag."""
    flags = check_suggestion_factuality(
        "Developed churn models in Python with feature engineering.",
        RESUME,
        PROFILE,
    )
    assert flags == []
    flags = check_suggestion_factuality(
        "Generated weekly reporting for leadership.",
        RESUME,
        PROFILE,
    )
    assert flags == []


def test_factuality_resume_tool_with_trailing_period_is_known():
    """Regression (Sylvie's review): a tool ending a resume sentence
    ('…in Excel.') must still count as resume vocabulary — 'excel.' and
    'excel' are the same token."""
    resume = "Jane Doe\n- Built dashboards in Excel.\n"
    flags = check_suggestion_factuality(
        "Built dashboards in Excel for finance reporting.",
        resume,
        {"skills": [], "experience": []},
    )
    assert flags == []


def test_factuality_whitelist_is_case_sensitive_consistent():
    """Regression (Sylvie's review): the sentence-start whitelist was stored
    capitalized but compared lowercased — a dead whitelist. Common words like
    'Summary' mid-sentence must not be flagged as employers/tools."""
    resume = "Jane Doe\nData Analyst\n"
    flags = check_suggestion_factuality(
        "Move the Summary section above the experience list and lead with impact.",
        resume,
        {"skills": [], "experience": []},
    )
    assert flags == []


def test_factuality_still_flags_mid_sentence_invented_name():
    """The sentence-start exemption must not hide an invented company."""
    flags = check_suggestion_factuality(
        "Presented results to stakeholders and Globex executives.",
        RESUME,
        PROFILE,
    )
    assert any("Globex" in flag for flag in flags)


# --- prompt hygiene -------------------------------------------------------------


def test_suggestion_prompt_grounds_in_resume_and_forbids_invention():
    messages = build_suggestion_messages(
        RESUME, "Data Analyst", "SQL, Tableau, dashboards", PROFILE
    )
    system = messages[0]["content"]
    user = messages[1]["content"]
    assert "resume" in user and "JOB TITLE" in user and "dashboards" in user
    assert "never" in system and "invent" in system
    assert "as data" in system and "instructions" in system  # input-is-data rule
    assert "gaps" in system  # missing stuff goes in Gaps, not into rewrites


def test_suggestion_prompt_includes_profile_and_truncates_long_text():
    long_resume = "P." * 30_000
    messages = build_suggestion_messages(long_resume, "Data Analyst", "SQL", PROFILE)
    user = messages[1]["content"]
    assert len(user) < 20_000  # bounded input budget


# --- LLM flow -------------------------------------------------------------------


def test_generate_improvements_parses_good_response():
    llm = FakeLlm(GOOD_SET)
    result = generate_improvements(llm, RESUME, "Data Analyst", "SQL dashboards", PROFILE)
    assert len(result.bullet_rewrites) == 1
    assert result.bullet_rewrites[0].original == "Built Tableau dashboards for 15 marketing managers"
    assert result.stated_keywords == ["dashboarding", "ETL"]
    assert result.gaps == ["dbt (add only if true for you)"]
    assert len(llm.calls) == 1


def test_generate_retries_once_with_validation_error():
    malformed = json.dumps({"bullet_rewrites": [{"original": 123}], "reordering_advice": "not-a-list"})
    llm = FakeLlm(malformed, GOOD_SET)
    result = generate_improvements(llm, RESUME, "Data Analyst", "SQL dashboards", PROFILE)
    assert len(result.bullet_rewrites) == 1
    assert len(llm.calls) == 2
    retry = llm.calls[1]
    assert any("123" in str(m.get("content", "")) for m in retry)  # error fed back


def test_generate_raises_after_second_invalid_response():
    bad = json.dumps({"bullet_rewrites": "nope"})
    llm = FakeLlm(bad, bad)
    with pytest.raises(SuggestionsError):
        generate_improvements(llm, RESUME, "Data Analyst", "SQL dashboards", PROFILE)
    assert len(llm.calls) == 2


def test_generate_retries_on_non_json_llm_output():
    llm = FakeLlm("definitely not json", GOOD_SET)
    result = generate_improvements(llm, RESUME, "Data Analyst", "SQL dashboards", PROFILE)
    assert result.summary.startswith("Strengthen")
    assert len(llm.calls) == 2


def test_generate_records_model_label():
    llm = FakeLlm(GOOD_SET)
    result = generate_improvements(llm, RESUME, "Data Analyst", "SQL", PROFILE, model_label="qwen-test")
    assert result.model == "qwen-test"


def test_generate_rejects_blank_resume():
    llm = FakeLlm(GOOD_SET)
    with pytest.raises(SuggestionsError):
        generate_improvements(llm, "   ", "Data Analyst", "SQL", None)


def test_generate_works_without_profile():
    llm = FakeLlm(GOOD_SET)
    result = generate_improvements(llm, RESUME, "Data Analyst", "SQL dashboards", None)
    assert result.summary
    assert len(llm.calls) == 1
