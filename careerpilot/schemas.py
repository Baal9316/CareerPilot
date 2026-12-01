"""Pydantic models that shape and validate LLM output.

Every LLM feature validates its output against one of these models before
it is shown to a user or stored — an unparseable response is retried once
with the validation error (see ``careerpilot.profiling``).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

Source = Literal["resume", "linkedin", "both"]


class Education(BaseModel):
    """One education entry, optionally attributed to its source text."""

    school: str = ""
    degree: str = ""
    dates: str = ""
    source: Source = "resume"


class Experience(BaseModel):
    """One employment entry, optionally attributed to its source text."""

    employer: str = ""
    title: str = ""
    dates: str = ""
    bullets: list[str] = Field(default_factory=list)
    source: Source = "resume"


class ProfileExtract(BaseModel):
    """Structured profile merged from a resume and an optional LinkedIn file.

    ``contacts`` maps a label (email, phone, linkedin, location, ...) to a
    value the user chose to expose. ``open_to_roles`` are roles the person
    themselves says they are open to — treated as strong signals when
    inferring target roles.
    """

    name: str = ""
    headline: str = ""
    contacts: dict[str, str] = Field(default_factory=dict)
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    open_to_roles: list[str] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)

    @field_validator("skills", "open_to_roles", mode="before")
    @classmethod
    def _lists(cls, value):
        if value is None:
            return []
        return value


class TargetRole(BaseModel):
    """One inferred role: what, at what level, in which industries, and why."""

    title: str
    seniority: str = ""
    industries: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)


class TargetRoleSet(BaseModel):
    """The 3-5 target roles inference may return."""

    roles: list[TargetRole] = Field(default_factory=list)

    @field_validator("roles")
    @classmethod
    def _count(cls, value: list[TargetRole]) -> list[TargetRole]:
        if not 3 <= len(value) <= 5:
            raise ValueError(f"must contain between 3 and 5 roles, got {len(value)}")
        return value


class CoverLetterDraft(BaseModel):
    """One cover letter plus the resume items it actually used (T12).

    ``used_resume_items`` is the LLM's own account of which profile facts
    the letter leans on, shown back to the user after generation.
    """

    letter: str
    used_resume_items: list[str] = Field(default_factory=list)


#: Referral statuses the app and the contacts table understand. The LLM is
#: asked to suggest one; anything else is normalized to 'none' (defensive).
REFERRAL_STATUSES = ("none", "discussed", "offered", "requested", "submitted")


class MeetingInsights(BaseModel):
    """Suggested read on one meeting, editable before anything is saved (T24).

    Produced from the meeting notes plus the contact's name/title/company —
    nothing else. ``suggested_referral_status`` is forced to ``'none'`` when
    the notes never mention a referral, even if the model suggested one.
    """

    summary: str
    action_items: list[str] = Field(default_factory=list)
    suggested_referral_status: str = "none"
    suggested_next_step: str = ""
    suggested_follow_up_date: str = ""

    @field_validator("suggested_referral_status")
    @classmethod
    def _referral_status(cls, value: str) -> str:
        if value not in REFERRAL_STATUSES:
            return "none"
        return value


class FollowUpDraft(BaseModel):
    """One follow-up email (subject + body) grounded in meeting notes."""

    subject: str
    body: str


#: Hard cap for the network connection message (brief: under 300 characters).
CONNECTION_MESSAGE_LIMIT = 300


class PersonKind(BaseModel):
    """One kind of person worth reaching (a role type, never a named individual)."""

    kind: str
    why: str = ""


class ExpansionSuggestions(BaseModel):
    """Network-expansion suggestions for one gap (T25 brief)."""

    people: list[PersonKind]
    connection_message: str = ""

    @field_validator("people")
    @classmethod
    def _people_count(cls, value: list[PersonKind]) -> list[PersonKind]:
        if not 2 <= len(value) <= 3:
            raise ValueError(f"must suggest between 2 and 3 kinds of people, got {len(value)}")
        return value

    @field_validator("connection_message")
    @classmethod
    def _message_length(cls, value: str) -> str:
        if len(value) > CONNECTION_MESSAGE_LIMIT:
            raise ValueError(
                f"connection message must be under {CONNECTION_MESSAGE_LIMIT} "
                f"characters, got {len(value)}"
            )
        return value
