"""T11 — resume-to-job matching with explainable, advisory scores.

Primary path: a grounded LLM call through ``careerpilot.llm.LlmClient``
(duck-typed: any object exposing ``complete_json(messages, *, max_tokens)``
works, so tests pass fakes). The verdict is validated against
:class:`MatchOutput`; an invalid response is retried once with the validation
error fed back, mirroring ``careerpilot.profiling``.

Fallback path: a deterministic keyword-overlap estimate so matching keeps
working without keys or when the LLM fails; the result's ``source`` records
which path produced it. Scores are advisory estimates, never hiring
predictions.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field, ValidationError, field_validator

from careerpilot.llm import LlmError, chat_messages

__all__ = [
    "MATCH_SYSTEM_PROMPT",
    "MatchOutput",
    "MatchResult",
    "build_match_messages",
    "deterministic_match",
    "match_resume_to_job",
]

MATCH_SYSTEM_PROMPT = (
    "You compare a candidate's resume against a job description and return an "
    "advisory compatibility score. Rules: ground every claim in the provided "
    "texts; never invent qualifications the resume does not state and never "
    "assume the job requires skills it does not mention; write skills as short "
    "lowercase labels without punctuation. The score is an estimate to help the "
    "candidate decide where to apply, not a hiring prediction. Respond with "
    "JSON only: {\"score\": 0-100, \"matched_skills\": [...], "
    "\"missing_skills\": [...], \"explanation\": \"...\"}"
)

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9+#.\-]{1,}")

#: Words too common to say anything about a match in the deterministic path.
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "you", "will", "work", "job", "role", "team",
    "experience", "skills", "requirements", "required", "requires", "require",
    "years", "using", "etc", "able", "ability", "strong", "good", "plus",
    "including", "include",
})


class MatchOutput(BaseModel):
    """A validated matching verdict from the LLM."""

    score: int = Field(default=0, ge=0, le=100)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    explanation: str = ""

    @field_validator("score", mode="before")
    @classmethod
    def _clamp_score(cls, value: Any) -> int:
        """Coerce the score to an int clamped to 0..100 (defensive)."""
        try:
            number = int(value)
        except (TypeError, ValueError):
            try:
                number = int(float(value))
            except (TypeError, ValueError):
                return 0
        return max(0, min(100, number))


@dataclass(frozen=True)
class MatchResult:
    """One explainable verdict for a resume/job pair.

    ``model`` records the LLM that produced it (None for the deterministic
    path); ``source`` is ``"llm"`` or ``"deterministic"``.
    """

    score: int
    matched_skills: list[str]
    missing_skills: list[str]
    explanation: str
    model: str | None = None
    source: str = "deterministic"


def build_match_messages(
    resume_text: str,
    job_title: str,
    job_description: str,
    extracted: dict | list | None = None,
) -> list[dict[str, str]]:
    """Build the LLM payload grounding the verdict in the real texts."""
    user = (
        "RESUME (the candidate's own document):\n"
        f"{resume_text[:8000]}\n\n"
    )
    if extracted:
        user += (
            "STRUCTURED PROFILE (extracted from the resume):\n"
            f"{json.dumps(extracted)[:4000]}\n\n"
        )
    user += (
        f"JOB TITLE: {job_title}\n\n"
        f"JOB DESCRIPTION:\n{job_description[:8000]}\n\n"
        "Compare the two and return the JSON verdict described in your instructions."
    )
    return chat_messages(MATCH_SYSTEM_PROMPT, user)


def _significant_tokens(text: str) -> set[str]:
    """Lowercased, stopword-filtered tokens used by the deterministic path.

    Trailing punctuation (e.g. the period in ``"PostgreSQL."``) is stripped so
    equivalent words normalize to the same token.
    """
    tokens: set[str] = set()
    for token in _WORD_RE.findall(text.lower()):
        token = token.rstrip(".,;:!?")
        if token and token not in _STOPWORDS:
            tokens.add(token)
    return tokens


def deterministic_match(resume_text: str, job_text: str) -> MatchResult:
    """Keyword-overlap estimate; scores 0..100, honestly labelled as fallback."""
    resume_tokens = _significant_tokens(resume_text)
    job_tokens = _significant_tokens(job_text)
    matched = sorted(token for token in job_tokens if token in resume_tokens)
    missing = sorted(job_tokens - set(matched))
    score = round(100 * len(matched) / len(job_tokens)) if job_tokens else 0
    if not job_tokens:
        explanation = "The job posting has no extractable keywords to compare."
    elif matched:
        explanation = (
            f"Automated keyword estimate: {len(matched)} of {len(job_tokens)} "
            f"job terms appear in the resume ({score}/100). Check the skills "
            "lists for a complete picture."
        )
    else:
        explanation = (
            "Automated keyword estimate: none of the job's key terms appeared "
            "in the resume (0/100). This is a coarse fallback — see the skills "
            "lists and review the job description yourself."
        )
    return MatchResult(score, matched, missing, explanation, model=None, source="deterministic")


def _json_verdict(llm: Any, messages: list[dict[str, str]], *, max_tokens: int = 4096) -> MatchOutput:
    """Call *llm* and validate against MatchOutput, retrying once on failure."""

    def _validate(raw: str | None) -> MatchOutput:
        if raw is None:
            raise LlmError("LLM returned an empty response.")
        return MatchOutput.model_validate_json(raw)

    raw: str | None = None
    try:
        raw = llm.complete_json(messages, max_tokens=max_tokens)
        return _validate(raw)
    except (LlmError, ValidationError) as exc:
        first_error = exc

    retry_messages = list(messages)
    if raw is not None:
        retry_messages.append({"role": "assistant", "content": raw})
    retry_messages.append(
        {
            "role": "user",
            "content": (
                "Your previous response failed validation with this error: "
                f"{first_error}\nReturn corrected JSON matching the schema exactly."
            ),
        }
    )
    raw = llm.complete_json(retry_messages, max_tokens=max_tokens)
    return _validate(raw)


def match_resume_to_job(
    llm: Any,
    resume_text: str,
    job_title: str,
    job_description: str,
    *,
    extracted: dict | list | None = None,
    model_label: str | None = None,
) -> MatchResult:
    """Score one resume against one job; LLM first, deterministic fallback.

    ``llm`` may be None or unconfigured, in which case (or when the LLM call
    fails) the deterministic keyword estimate is returned. An empty resume or
    an empty job short-circuits to a 0 score without calling the LLM.
    """
    if not resume_text.strip():
        return deterministic_match("", f"{job_title}\n{job_description}")
    if not (job_title.strip() or job_description.strip()):
        return deterministic_match(resume_text, "")
    if llm is not None and getattr(llm, "configured", False):
        try:
            verdict = _json_verdict(
                llm,
                build_match_messages(resume_text, job_title, job_description, extracted),
            )
            return MatchResult(
                score=verdict.score,
                matched_skills=verdict.matched_skills,
                missing_skills=verdict.missing_skills,
                explanation=verdict.explanation,
                model=model_label,
                source="llm",
            )
        except Exception:
            # Any client failure (network, timeout, auth, validation) falls
            # back to the deterministic estimate — matching must never crash
            # the page because the external LLM misbehaved.
            pass
    return deterministic_match(resume_text, f"{job_title}\n{job_description}")
