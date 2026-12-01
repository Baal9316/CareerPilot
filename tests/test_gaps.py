"""T25 (brief) tests — network-gap calculation and expansion suggestions.

The gap computation is deterministic and LLM-free; the expansion call is
faked (``FakeLlm``). Coverage: gap rules (no contact / no referral / covered),
status ranking, the no-saved-jobs → target-roles fallback, grounding (only
profile + gap facts reach the model), the never-invent-names rule, and the
300-character connection-message guard with retry-once semantics.
"""

from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from careerpilot import gaps
from careerpilot.schemas import CONNECTION_MESSAGE_LIMIT, ExpansionSuggestions
from tests.test_profiling import FakeLlm

PROFILE = {
    "name": "Jordan Sample",
    "headline": "Data Analyst at Example Corp",
    "summary": "Data analyst with five years of analytics experience.",
    "skills": ["SQL", "Python", "Tableau"],
    "raw_resume_text": "SECRET-RAW-RESUME-LINE",  # sentinel: must never reach the model
}

GOOD_SUGGESTION = json.dumps(
    {
        "people": [
            {"kind": "Team member in the data team", "why": "Can refer you internally"},
            {"kind": "Recruiter for analytics", "why": "Owns the current opening"},
        ],
        "connection_message": (
            "Hi! I'm exploring Senior Data Analyst roles at Skyline Health and "
            "would love to learn about the team."
        ),
    }
)


def _app(company, status="saved", title="Data Analyst"):
    return {"job_title": title, "job_company": company, "status": status}


def _contact(company, referral_status="none"):
    return {"company": company, "referral_status": referral_status}


# --- compute_gaps: the deterministic rules -----------------------------------


def test_no_contacts_means_every_pursued_company_is_a_gap():
    result = gaps.compute_gaps(
        [_app("BluePeak Analytics"), _app("Skyline Health", status="applied")], []
    )
    companies = {g.company for g in result}
    assert companies == {"BluePeak Analytics", "Skyline Health"}
    assert all(g.reason == "No contacts at this company yet." for g in result)


def test_contact_without_referral_is_still_a_gap():
    result = gaps.compute_gaps(
        [_app("BluePeak Analytics")], [_contact("BluePeak Analytics")]
    )
    assert len(result) == 1
    assert result[0].company == "BluePeak Analytics"
    assert result[0].reason == "Contacts exist, but no referral yet."


def test_contact_with_referral_covers_the_company():
    for status in ("discussed", "offered", "requested", "submitted"):
        result = gaps.compute_gaps(
            [_app("BluePeak Analytics")], [_contact("BluePeak Analytics", status)]
        )
        assert result == []


def test_gaps_rank_by_most_active_application_status():
    result = gaps.compute_gaps(
        [
            _app("SavedCo", status="saved"),
            _app("AppliedCo", status="applied"),
            _app("InterviewCo", status="interviewing"),
        ],
        [],
    )
    order = [g.company for g in result]
    assert order == ["InterviewCo", "AppliedCo", "SavedCo"]


def test_multiple_apps_at_one_company_collapse_into_best_status():
    result = gaps.compute_gaps(
        [
            _app("BluePeak Analytics", status="saved", title="Data Analyst"),
            _app("BluePeak Analytics", status="interviewing", title="Senior Data Analyst"),
        ],
        [],
    )
    assert len(result) == 1
    gap = result[0]
    assert gap.status == "interviewing"
    assert gap.job_titles == ("Data Analyst", "Senior Data Analyst")
    assert gap.applications == 2


def test_applications_without_company_are_ignored():
    result = gaps.compute_gaps([{"job_title": "X", "job_company": "", "status": "saved"}], [])
    assert result == []


def test_no_applications_falls_back_to_target_roles():
    roles = [{"title": "Data Analyst"}, {"title": "Product Manager"}]
    result = gaps.compute_gaps([], [], roles)
    assert [g.company for g in result] == ["Data Analyst", "Product Manager"]
    assert all("target roles" in g.reason for g in result)


def test_no_applications_and_no_roles_means_no_gaps():
    assert gaps.compute_gaps([], []) == []
    assert gaps.compute_gaps([], [], [{"title": ""}]) == []


# --- expansion_suggestions: one grounded LLM call ----------------------------


def _single_gap():
    return gaps.Gap(
        company="Skyline Health",
        job_titles=("Senior Data Analyst",),
        status="applied",
        reason="No contacts at this company yet.",
    )


def test_expansion_returns_validated_people_and_message():
    llm = FakeLlm(GOOD_SUGGESTION)
    suggestion = gaps.expansion_suggestions(llm, PROFILE, _single_gap())
    assert len(suggestion.people) == 2
    assert suggestion.people[0].kind == "Team member in the data team"
    assert len(suggestion.connection_message) <= CONNECTION_MESSAGE_LIMIT
    assert len(llm.calls) == 1


def test_expansion_prompt_grounds_only_in_gap_and_profile():
    llm = FakeLlm(GOOD_SUGGESTION)
    gaps.expansion_suggestions(llm, PROFILE, _single_gap())
    user = llm.calls[0][1]["content"]
    system = llm.calls[0][0]["content"].lower()
    assert "Skyline Health" in user          # the gap company
    assert "Senior Data Analyst" in user     # the pursued role
    assert "Jordan Sample" in user           # profile facts
    assert "SECRET-RAW-RESUME-LINE" not in user  # raw resume never leaks
    assert "never invent" in system
    assert "real names" in system            # no invented individuals


def test_expansion_retries_once_when_people_count_is_wrong():
    wrong = json.dumps({"people": [{"kind": "Only one"}], "connection_message": "Hi!"})
    llm = FakeLlm(wrong, GOOD_SUGGESTION)
    suggestion = gaps.expansion_suggestions(llm, PROFILE, _single_gap())
    assert len(suggestion.people) == 2
    assert len(llm.calls) == 2


def test_expansion_retries_once_when_message_is_too_long():
    too_long = json.dumps({"people": [{"kind": "A", "why": "B"}, {"kind": "C"}], "connection_message": "x" * (CONNECTION_MESSAGE_LIMIT + 1)})
    llm = FakeLlm(too_long, GOOD_SUGGESTION)
    suggestion = gaps.expansion_suggestions(llm, PROFILE, _single_gap())
    assert len(suggestion.connection_message) <= CONNECTION_MESSAGE_LIMIT
    assert len(llm.calls) == 2


def test_expansion_two_failures_raise_gap_error():
    too_long = json.dumps({"people": [{"kind": "A"}, {"kind": "B"}], "connection_message": "y" * (CONNECTION_MESSAGE_LIMIT + 1)})
    llm = FakeLlm(too_long, too_long)
    with pytest.raises(gaps.GapError, match="after one retry"):
        gaps.expansion_suggestions(llm, PROFILE, _single_gap())


# --- schema-level guard ------------------------------------------------------


def test_connection_message_limit_is_enforced_at_validation():
    with pytest.raises(ValidationError):
        ExpansionSuggestions(
            people=[{"kind": "A"}, {"kind": "B"}],
            connection_message="z" * (CONNECTION_MESSAGE_LIMIT + 1),
        )
    # exactly at the limit is fine
    ok = ExpansionSuggestions(
        people=[{"kind": "A"}, {"kind": "B"}],
        connection_message="z" * CONNECTION_MESSAGE_LIMIT,
    )
    assert len(ok.connection_message) == CONNECTION_MESSAGE_LIMIT


def test_people_count_is_enforced_at_validation():
    with pytest.raises(ValidationError):
        ExpansionSuggestions(people=[{"kind": "A"}], connection_message="hi")
    with pytest.raises(ValidationError):
        ExpansionSuggestions(people=[{"kind": "A"}, {"kind": "B"}, {"kind": "C"}, {"kind": "D"}], connection_message="hi")
