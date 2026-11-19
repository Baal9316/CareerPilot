"""T11 matching tests — fake LLM, no network; plus match repository CRUD."""

import json
import sqlite3
from typing import Any

import pytest

from careerpilot import matching, repository
from careerpilot.db import get_connection, init_db
from careerpilot.llm import LlmError

RESUME = "Python developer skilled in SQL, FastAPI and pytest."
JOB_TITLE = "Backend Engineer"
JOB_DESC = "Backend engineer. Requires Python, Docker and PostgreSQL."


class FakeLlm:
    """Scriptable fake client; yields payloads in order, repeating the last one.

    Exceptions re-raise on every call (so retry paths see them twice).
    """

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    @property
    def configured(self):
        return True

    def complete_json(self, messages, *, max_tokens=4096):
        self.calls.append((messages, max_tokens))
        if not self.payloads:
            payload = getattr(self, "_last", "{}")
        else:
            payload = self.payloads.pop(0)
            self._last = payload
        if isinstance(payload, Exception):
            raise payload
        return payload


def _verdict(score: Any = 82, matched=("python", "sql"), missing=("docker",), explanation="Solid base; Docker missing."):
    return json.dumps(
        {"score": score, "matched_skills": list(matched), "missing_skills": list(missing), "explanation": explanation}
    )


# --- deterministic path ------------------------------------------------------


def test_deterministic_overlap():
    result = matching.deterministic_match(RESUME, f"{JOB_TITLE}\n{JOB_DESC}")
    assert result.source == "deterministic"
    assert result.model is None
    assert "python" in result.matched_skills
    assert "docker" in result.missing_skills
    assert 0 <= result.score <= 100


def test_deterministic_no_job_keywords():
    result = matching.deterministic_match(RESUME, "")
    assert result.score == 0
    assert "no extractable keywords" in result.explanation


def test_deterministic_full_overlap_scores_100():
    resume = "python docker postgresql backend engineer"
    result = matching.deterministic_match(resume, f"Backend Engineer\nPython Docker PostgreSQL")
    assert result.score == 100
    assert not result.missing_skills


def test_deterministic_trailing_punctuation_normalized():
    result = matching.deterministic_match("PostgreSQL experience", "Requires PostgreSQL, Docker.")
    assert "postgresql" in result.matched_skills
    assert result.score == 50  # postgresql matched, docker missing -> 1 of 2


# --- LLM path ----------------------------------------------------------------


def test_llm_path_grounds_and_uses_verdict():
    fake = FakeLlm([_verdict()])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC, model_label="Qwen3.6-35B-A3B")
    assert result.source == "llm"
    assert result.score == 82
    assert result.model == "Qwen3.6-35B-A3B"
    assert result.matched_skills == ["python", "sql"]
    assert "docker" in result.missing_skills
    assert len(fake.calls) == 1
    system, user = fake.calls[0][0][0], fake.calls[0][0][1]
    assert "advisory" in system["content"]
    assert RESUME in user["content"]
    assert JOB_DESC in user["content"]
    assert fake.calls[0][1] == 4096


def test_llm_score_is_clamped():
    fake = FakeLlm([_verdict(score=150)])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).score == 100
    fake = FakeLlm([_verdict(score=-3)])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).score == 0


def test_llm_invalid_json_falls_back_to_deterministic():
    fake = FakeLlm(["this is not json"])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "deterministic"
    assert len(fake.calls) == 2  # one retry attempted


def test_llm_error_falls_back_to_deterministic():
    fake = FakeLlm([LlmError("boom")])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "deterministic"
    assert len(fake.calls) == 2


def test_unconfigured_llm_falls_back_to_deterministic():
    result = matching.match_resume_to_job(None, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "deterministic"


def test_validation_error_retries_with_feedback():
    bad = json.dumps({"score": 60, "matched_skills": "oops", "missing_skills": [], "explanation": "x"})
    good = _verdict(score=88)
    fake = FakeLlm([bad, good])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "llm"
    assert result.score == 88
    assert len(fake.calls) == 2
    assert "failed validation" in fake.calls[1][0][-1]["content"]


def test_build_messages_include_structured_profile():
    messages = matching.build_match_messages(RESUME, JOB_TITLE, JOB_DESC, extracted={"skills": ["python"]})
    assert "STRUCTURED PROFILE" in messages[1]["content"]
    assert '"skills"' in messages[1]["content"]


# --- LLM response shape and boundaries ---------------------------------------


def test_llm_extra_json_fields_are_tolerated():
    verdict = json.loads(_verdict())
    verdict["unexpected_field"] = "ignored"
    fake = FakeLlm([json.dumps(verdict)])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "llm"
    assert result.score == 82


def test_llm_json_array_falls_back():
    fake = FakeLlm(["[1, 2, 3]"])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).source == "deterministic"


def test_llm_empty_string_falls_back():
    fake = FakeLlm([""])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).source == "deterministic"


def test_llm_float_score_rounds_down():
    fake = FakeLlm([_verdict(score=88.7)])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).score == 88


def test_llm_string_score_parses():
    fake = FakeLlm([_verdict(score="85")])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).score == 85


def test_llm_none_score_clamps_to_zero():
    fake = FakeLlm([_verdict(score=None)])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).score == 0


def test_score_boundaries_zero_and_hundred():
    fake = FakeLlm([_verdict(score=0)])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).score == 0
    fake = FakeLlm([_verdict(score=100)])
    assert matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC).score == 100


def test_llm_empty_skills_lists_are_kept():
    fake = FakeLlm([_verdict(matched=(), missing=())])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "llm"
    assert result.matched_skills == []
    assert result.missing_skills == []


# --- fallback behaviour ------------------------------------------------------


def test_llm_timeout_falls_back():
    import httpx

    fake = FakeLlm([httpx.TimeoutException("request timed out")])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "deterministic"
    assert len(fake.calls) == 1  # timeout is terminal, no retry


def test_any_client_failure_falls_back():
    fake = FakeLlm([RuntimeError("connection refused")])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "deterministic"


# --- incomplete inputs -------------------------------------------------------


def test_empty_resume_scores_zero_without_llm_call():
    fake = FakeLlm([_verdict(score=95)])  # would succeed if called
    result = matching.match_resume_to_job(fake, "", JOB_TITLE, JOB_DESC)
    assert result.source == "deterministic"
    assert result.score == 0
    assert fake.calls == []  # the LLM is never consulted for an empty resume


def test_empty_job_scores_zero_without_llm_call():
    fake = FakeLlm([_verdict(score=95)])
    result = matching.match_resume_to_job(fake, RESUME, "", "")
    assert result.source == "deterministic"
    assert result.score == 0
    assert fake.calls == []


def test_missing_job_description_uses_title_only():
    fake = FakeLlm([_verdict(score=60)])
    result = matching.match_resume_to_job(fake, RESUME, "Backend Engineer", "")
    assert result.source == "llm"  # title alone is enough to score


# --- grounding and privacy ---------------------------------------------------


def test_system_prompt_grounds_and_disallows_invention():
    prompt = matching.MATCH_SYSTEM_PROMPT.lower()
    assert "never invent" in prompt
    assert "ground" in prompt
    assert "advisory" in prompt


def test_failure_error_never_leaks_key_or_resume_content():
    secret = "sk-SENTINEL-1234567890"
    resume_snippet = "PRIVATE RESUME LINE 42"
    fake = FakeLlm([LlmError(f"auth failed with {secret}; saw {resume_snippet}")])
    result = matching.match_resume_to_job(fake, RESUME, JOB_TITLE, JOB_DESC)
    assert result.source == "deterministic"
    rendered = repr(result) + result.explanation
    assert secret not in rendered
    assert "PRIVATE RESUME LINE 42" not in rendered


# --- match repository --------------------------------------------------------


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.db"
    init_db(path)
    connection = get_connection(path)
    yield connection
    connection.close()


def _seed_pair(conn):
    profile_id = repository.create_profile(conn, name="Ada")
    resume_id = repository.create_resume(
        conn, profile_id=profile_id, filename="cv.pdf", file_type="pdf", raw_text=RESUME, parser="pymupdf"
    )
    job_id = repository.upsert_job(
        conn, source="sample", external_id="j1", title=JOB_TITLE, company="Acme", description=JOB_DESC
    )
    return profile_id, resume_id, job_id


def test_create_or_update_match_upserts(conn):
    _, resume_id, job_id = _seed_pair(conn)
    first = repository.create_or_update_match(
        conn, resume_id=resume_id, job_id=job_id, score=70,
        matched_skills=["python"], missing_skills=["docker"], explanation="v1", model="m1",
    )
    second = repository.create_or_update_match(
        conn, resume_id=resume_id, job_id=job_id, score=95,
        matched_skills=["python"], missing_skills=[], explanation="v2", model="m2",
    )
    assert first == second  # same row, refreshed
    match = repository.get_match(conn, resume_id=resume_id, job_id=job_id)
    assert match is not None
    assert match["score"] == 95
    assert match["explanation"] == "v2"
    assert match["matched_skills"] == ["python"]


def test_rematching_never_duplicates_rows(conn):
    _, resume_id, job_id = _seed_pair(conn)
    for score in (10, 40, 90):
        repository.create_or_update_match(
            conn, resume_id=resume_id, job_id=job_id, score=score,
            matched_skills=["python"], missing_skills=[], explanation=f"v{score}", model=None,
        )
    count = conn.execute("SELECT COUNT(*) FROM matches WHERE resume_id = ?", (resume_id,)).fetchone()[0]
    assert count == 1
    refreshed = repository.get_match(conn, resume_id=resume_id, job_id=job_id)
    assert refreshed is not None
    assert refreshed["score"] == 90


def test_match_explanation_and_skills_roundtrip(conn):
    _, resume_id, job_id = _seed_pair(conn)
    repository.create_or_update_match(
        conn, resume_id=resume_id, job_id=job_id, score=64,
        matched_skills=["python", "sql"], missing_skills=["docker"],
        explanation="Solid base; Docker missing.", model="Qwen3.6-35B-A3B",
    )
    match = repository.get_match(conn, resume_id=resume_id, job_id=job_id)
    assert match is not None
    assert match["matched_skills"] == ["python", "sql"]
    assert match["missing_skills"] == ["docker"]
    assert match["explanation"] == "Solid base; Docker missing."
    assert match["model"] == "Qwen3.6-35B-A3B"


def test_empty_skill_lists_roundtrip(conn):
    _, resume_id, job_id = _seed_pair(conn)
    repository.create_or_update_match(
        conn, resume_id=resume_id, job_id=job_id, score=50,
        matched_skills=[], missing_skills=[], explanation="No skills listed.", model=None,
    )
    match = repository.get_match(conn, resume_id=resume_id, job_id=job_id)
    assert match is not None
    assert match["matched_skills"] == []
    assert match["missing_skills"] == []


def test_create_or_update_match_rejects_bad_score(conn):
    _, resume_id, job_id = _seed_pair(conn)
    with pytest.raises(ValueError, match="score"):
        repository.create_or_update_match(
            conn, resume_id=resume_id, job_id=job_id, score=101,
            matched_skills=[], missing_skills=[], explanation="", model=None,
        )
    bad_score: Any = "high"
    with pytest.raises(ValueError, match="score"):
        repository.create_or_update_match(
            conn, resume_id=resume_id, job_id=job_id, score=bad_score,
            matched_skills=[], missing_skills=[], explanation="", model=None,
        )


def test_list_matches_sorted_with_job_details(conn):
    profile_id, resume_id, job_id = _seed_pair(conn)
    job2 = repository.upsert_job(
        conn, source="sample", external_id="j2", title="Data Scientist", company="Beta", description="Python stats"
    )
    repository.create_or_update_match(
        conn, resume_id=resume_id, job_id=job_id, score=30,
        matched_skills=[], missing_skills=[], explanation="meh", model=None,
    )
    repository.create_or_update_match(
        conn, resume_id=resume_id, job_id=job2, score=90,
        matched_skills=["python"], missing_skills=[], explanation="great", model=None,
    )
    matches = repository.list_matches(conn, profile_id=profile_id)
    assert len(matches) == 2
    assert [m["job_id"] for m in matches] == [job2, job_id]  # highest score first
    assert matches[0]["job_title"] == "Data Scientist"
    assert matches[0]["job_company"] == "Beta"
    assert matches[0]["matched_skills"] == ["python"]


def test_get_latest_resume(conn):
    profile_id = repository.create_profile(conn, name="Ada")
    repository.create_resume(conn, profile_id=profile_id, filename="a.pdf", file_type="pdf", raw_text="one", parser="pymupdf")
    repository.create_resume(conn, profile_id=profile_id, filename="b.docx", file_type="docx", raw_text="two", parser="python-docx")
    latest = repository.get_latest_resume(conn, profile_id=profile_id)
    assert latest["filename"] == "b.docx"
    assert repository.get_latest_resume(conn, profile_id=9999) is None
