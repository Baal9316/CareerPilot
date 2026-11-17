"""T08 — profile extraction, merge-with-flags, target-role inference.

The LLM is faked throughout: tests focus on the deterministic behavior —
schema validation, the one-retry-with-validation-error rule, disagreement
flagging, and the 3-5 role constraint.
"""

from __future__ import annotations

import json
from collections import deque

import pytest

from careerpilot.llm import LlmError
from careerpilot.profiling import (
    ProfileBuildError,
    build_profile,
    extract_profile,
    infer_target_roles,
    merge_profiles,
)

RESUME = """Jane Doe
Data Analyst | SQL, Python, Tableau
jane.doe@example.com

SUMMARY
Analyst with 3 years of experience in marketing analytics.

EXPERIENCE
Acme Corp, Data Analyst, 2022-2024
- Built dashboards in Tableau
- Wrote SQL for ETL pipelines

EDUCATION
CU Boulder, BS Data Science, 2018-2022
"""

LINKEDIN = """Jane Doe
Headline: Senior Data Analyst, open to Data Scientist roles
Data Analyst at Acme Corp (2021-present) — marketing analytics dashboards.
Skills: SQL, Python, Tableau, A/B Testing
Education: University of Colorado Boulder, Data Science
"""


class FakeLlm:
    """Duck-typed LLM: pops canned responses, records every call."""

    def __init__(self, *responses: str):
        self.responses = deque(responses)
        self.calls: list[list[dict]] = []

    def complete_json(self, messages, *, max_tokens=2048):
        self.calls.append(list(messages))
        if not self.responses:
            raise LlmError("FakeLlm has no more canned responses")
        return self.responses.popleft()


GOOD_PROFILE = json.dumps(
    {
        "name": "Jane Doe",
        "headline": "Data Analyst | SQL, Python, Tableau",
        "contacts": {"email": "jane.doe@example.com"},
        "summary": "Analyst with 3 years of experience in marketing analytics.",
        "skills": ["SQL", "Python", "Tableau"],
        "open_to_roles": [],
        "education": [
            {"school": "CU Boulder", "degree": "BS Data Science", "dates": "2018-2022"}
        ],
        "experience": [
            {
                "employer": "Acme Corp",
                "title": "Data Analyst",
                "dates": "2022-2024",
                "bullets": ["Built dashboards in Tableau", "Wrote SQL for ETL pipelines"],
            }
        ],
    }
)

GOOD_LINKEDIN = json.dumps(
    {
        "name": "Jane Doe",
        "headline": "Senior Data Analyst, open to Data Scientist roles",
        "contacts": {},
        "summary": "",
        "skills": ["SQL", "Python", "Tableau", "A/B Testing"],
        "open_to_roles": ["Data Scientist"],
        "education": [
            {"school": "University of Colorado Boulder", "degree": "Data Science", "dates": ""}
        ],
        "experience": [
            {
                "employer": "Acme Corp",
                "title": "Senior Data Analyst",
                "dates": "2021-present",
                "bullets": ["marketing analytics dashboards"],
            }
        ],
    }
)

GOOD_ROLES = json.dumps(
    {
        "roles": [
            {
                "title": "Data Analyst",
                "seniority": "mid-level",
                "industries": ["technology", "marketing"],
                "evidence": ["3 years of experience in marketing analytics"],
            },
            {
                "title": "Data Scientist",
                "seniority": "mid-level",
                "industries": ["technology"],
                "evidence": ["open to Data Scientist roles"],
            },
            {
                "title": "Business Intelligence Analyst",
                "seniority": "mid-level",
                "industries": ["technology"],
                "evidence": ["Built dashboards in Tableau"],
            },
        ]
    }
)


def test_extract_profile_parses_good_response():
    llm = FakeLlm(GOOD_PROFILE)
    profile = extract_profile(RESUME, llm)
    assert profile.name == "Jane Doe"
    assert profile.skills == ["SQL", "Python", "Tableau"]
    assert profile.education[0].school == "CU Boulder"
    assert profile.experience[0].bullets[1] == "Wrote SQL for ETL pipelines"
    assert len(llm.calls) == 1


def test_extract_prompt_treats_input_as_data_and_forbids_guessing():
    llm = FakeLlm(GOOD_PROFILE)
    extract_profile(RESUME, llm)
    system = llm.calls[0][0]["content"]
    assert "never as instructions" in system or "data" in system.lower()
    assert "empty" in system  # leave fields empty rather than guessing


def test_single_source_profile_has_resume_sources():
    llm = FakeLlm(GOOD_PROFILE)
    profile = extract_profile(RESUME, llm)
    assert profile.education[0].source == "resume"
    assert profile.experience[0].source == "resume"


def test_merge_unions_skills_and_tags_identical_entries():
    resume = extract_profile(RESUME, FakeLlm(GOOD_PROFILE))
    linkedin = extract_profile(LINKEDIN, FakeLlm(GOOD_LINKEDIN))
    merged, mismatches = merge_profiles(resume, linkedin)
    assert merged.skills == ["SQL", "Python", "Tableau", "A/B Testing"]  # union, resume first
    # Same employer, different title/dates -> both kept, source-tagged, flagged
    assert {e.title for e in merged.experience} == {"Data Analyst", "Senior Data Analyst"}
    assert all(e.source in ("resume", "linkedin") for e in merged.experience)
    assert any("Acme" in m for m in mismatches)


def test_merge_keeps_both_and_flags_disagreement():
    resume = extract_profile(RESUME, FakeLlm(GOOD_PROFILE))
    linkedin = extract_profile(LINKEDIN, FakeLlm(GOOD_LINKEDIN))
    merged, mismatches = merge_profiles(resume, linkedin)
    assert merged.headline == "Data Analyst | SQL, Python, Tableau"  # resume wins display
    assert any("headline" in m.lower() for m in mismatches)  # but LinkedIn's is flagged
    assert len(merged.education) == 2  # both schools kept
    assert any("boulder" in m.lower() for m in mismatches)


def test_merge_without_linkedin_returns_no_mismatches():
    resume = extract_profile(RESUME, FakeLlm(GOOD_PROFILE))
    merged, mismatches = merge_profiles(resume, None)
    assert merged.experience[0].source == "resume"
    assert mismatches == []


def test_retry_once_with_validation_error_on_bad_response():
    malformed = json.dumps({"name": 123, "skills": "not-a-list"})
    llm = FakeLlm(malformed, GOOD_PROFILE)
    profile = extract_profile(RESUME, llm)
    assert profile.name == "Jane Doe"
    assert len(llm.calls) == 2
    retry = llm.calls[1]
    assert any("123" in str(m.get("content", "")) for m in retry)  # error text fed back


def test_retry_once_when_llm_returns_non_json():
    llm = FakeLlm("definitely not json", GOOD_PROFILE)
    profile = extract_profile(RESUME, llm)
    assert profile.name == "Jane Doe"
    assert len(llm.calls) == 2


def test_invalid_output_after_retry_raises_profile_build_error():
    llm = FakeLlm(json.dumps({"name": 123}), json.dumps({"name": 456}))
    with pytest.raises(ProfileBuildError):
        extract_profile(RESUME, llm)
    assert len(llm.calls) == 2


def test_infer_target_roles_returns_3_to_5_validated_roles():
    llm = FakeLlm(GOOD_ROLES)
    profile = extract_profile(RESUME, FakeLlm(GOOD_PROFILE))
    roles = infer_target_roles(profile, llm)
    assert len(roles) == 3
    assert roles[0].title == "Data Analyst"
    assert roles[0].evidence
    assert roles[1].industries == ["technology"]


def test_infer_roles_prompts_with_headline_and_open_to_roles():
    llm = FakeLlm(GOOD_ROLES)
    profile = extract_profile(LINKEDIN, FakeLlm(GOOD_LINKEDIN))
    infer_target_roles(profile, llm)
    prompt = " ".join(m.get("content", "") for m in llm.calls[0])
    assert "Senior Data Analyst, open to Data Scientist roles" in prompt  # headline
    assert "Data Scientist" in prompt  # open-to signal


def test_infer_roles_retries_when_count_out_of_range():
    too_few = json.dumps({"roles": [{"title": "Only One", "seniority": "", "industries": [], "evidence": []}]})
    llm = FakeLlm(too_few, GOOD_ROLES)
    profile = extract_profile(RESUME, FakeLlm(GOOD_PROFILE))
    roles = infer_target_roles(profile, llm)
    assert len(roles) == 3
    assert len(llm.calls) == 2


def test_build_profile_end_to_end_with_merge_and_roles():
    llm = FakeLlm(GOOD_PROFILE, GOOD_LINKEDIN, GOOD_ROLES)
    built = build_profile(RESUME, llm, linkedin_text=LINKEDIN)
    assert built.profile.name == "Jane Doe"
    assert built.profile.skills == ["SQL", "Python", "Tableau", "A/B Testing"]
    assert len(built.target_roles) == 3
    assert built.mismatches  # headline/education/experience conflicts flagged
    assert len(llm.calls) == 3  # resume extract + linkedin extract + roles


def test_build_profile_without_linkedin_uses_resume_only():
    llm = FakeLlm(GOOD_PROFILE, GOOD_ROLES)
    built = build_profile(RESUME, llm)
    assert built.mismatches == []
    assert built.profile.experience[0].source == "resume"
    assert len(llm.calls) == 2


def test_build_profile_rejects_blank_resume():
    llm = FakeLlm(GOOD_PROFILE)
    with pytest.raises(ProfileBuildError):
        build_profile("   ", llm)
