"""T12 tests — grounded cover-letter generation, drafting and storage.

The LLM is faked (``FakeLlm`` from test_profiling) so nothing touches the
network. Grounding rules are asserted from the assembled prompt: only the
extracted profile fields and the job posting may be passed; raw resume text
must never reach the model; the invention guard must be explicit.
"""

from __future__ import annotations

import io
import json

import pytest
from docx import Document

from careerpilot import cover_letters as cl
from careerpilot import repository as repo
from careerpilot.db import get_connection, init_db
from tests.test_profiling import FakeLlm

PROFILE = {
    "name": "Jordan Sample",
    "headline": "Data Analyst at Example Corp",
    "contacts": {"email": "jordan@example.com", "location": "Denver, CO"},
    "summary": "Data analyst with five years of analytics experience.",
    "skills": ["SQL", "Python", "Tableau"],
    "open_to_roles": ["Data Analyst"],
    "education": [
        {"school": "CU Boulder", "degree": "MS Business Analytics", "dates": "2024-2026"}
    ],
    "experience": [
        {
            "employer": "Example Corp",
            "title": "Data Analyst",
            "dates": "2021-2024",
            "bullets": ["Built Tableau dashboards used by executives"],
        }
    ],
}

JOB = {
    "title": "Senior Data Analyst",
    "company": "Skyline Health",
    "location": "Remote (US)",
    "description": "Build population-health dashboards with SQL and Tableau. Five years of analytics experience.",
}

GOOD_DRAFT = json.dumps(
    {
        "letter": "Dear Hiring Manager,\n\nI am eager to apply for the Senior Data Analyst role.",
        "used_resume_items": ["SQL", "built Tableau dashboards", "MS Business Analytics"],
    }
)


def _user_prompt_of(llm) -> str:
    return llm.calls[0][1]["content"]


def _system_prompt_of(llm) -> str:
    return llm.calls[0][0]["content"]


# --- generation -------------------------------------------------------------


def test_build_cover_letter_returns_letter_and_used_items():
    llm = FakeLlm(GOOD_DRAFT)
    draft = cl.build_cover_letter(llm, PROFILE, JOB, tone="formal", length="standard")
    assert "eager to apply" in draft.letter
    assert draft.used_resume_items == ["SQL", "built Tableau dashboards", "MS Business Analytics"]
    assert len(llm.calls) == 1


def test_prompt_grounds_only_in_profile_and_job():
    llm = FakeLlm(GOOD_DRAFT)
    cl.build_cover_letter(llm, PROFILE, JOB)
    user = _user_prompt_of(llm)
    # The posting is in the prompt…
    assert "Skyline Health" in user
    assert "population-health dashboards" in user
    # …and so are profile facts (grounding inputs).
    assert "Jordan Sample" in user
    assert "MS Business Analytics" in user


def test_raw_resume_text_never_reaches_the_model():
    """Passing a full profiles row must not leak raw text into the prompt."""
    llm = FakeLlm(GOOD_DRAFT)
    with_raw = {**PROFILE, "raw_resume_text": "SECRET-RAW-RESUME-LINE", "target_roles": [{"title": "x"}]}
    cl.build_cover_letter(llm, with_raw, JOB)
    user = _user_prompt_of(llm)
    assert "SECRET-RAW-RESUME-LINE" not in user
    assert "raw_resume_text" not in user
    assert "target_roles" not in user


def test_system_prompt_forbids_invention():
    llm = FakeLlm(GOOD_DRAFT)
    cl.build_cover_letter(llm, PROFILE, JOB)
    system = _system_prompt_of(llm).lower()
    assert "never invent" in system
    assert "treat all input text" in system  # text-as-data rule


def test_tone_and_length_options_reach_the_prompt():
    llm = FakeLlm(GOOD_DRAFT)
    cl.build_cover_letter(llm, PROFILE, JOB, tone="warm", length="short")
    user = _user_prompt_of(llm).lower()
    assert "warm" in user and "short" in user
    llm2 = FakeLlm(GOOD_DRAFT)
    cl.build_cover_letter(llm2, PROFILE, JOB, tone="formal", length="standard")
    user2 = _user_prompt_of(llm2).lower()
    assert "formal" in user2 and "standard" in user2
    assert user != user2


def test_malformed_response_is_retried_once_then_succeeds():
    llm = FakeLlm("not json at all", GOOD_DRAFT)
    draft = cl.build_cover_letter(llm, PROFILE, JOB)
    assert draft.used_resume_items
    assert len(llm.calls) == 2
    # The retry round carries the bad assistant output back and feeds the
    # validation error to the model (4 messages: system, user, assistant, fix).
    retry_messages = llm.calls[1]
    assert len(retry_messages) == 4
    assert retry_messages[2]["role"] == "assistant"
    assert "failed validation" in retry_messages[3]["content"]


def test_wrong_shape_but_valid_json_is_retried():
    llm = FakeLlm("{}", GOOD_DRAFT)  # missing required 'letter'
    draft = cl.build_cover_letter(llm, PROFILE, JOB)
    assert draft.letter
    assert len(llm.calls) == 2


def test_two_failures_raise_cover_letter_error():
    llm = FakeLlm("not json", "still not json")
    with pytest.raises(cl.CoverLetterError, match="after one retry"):
        cl.build_cover_letter(llm, PROFILE, JOB)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"tone": "sarcastic"}, "tone must be one of"),
        ({"length": "novel"}, "length must be one of"),
    ],
)
def test_unknown_tone_or_length_rejected(kwargs, message):
    with pytest.raises(ValueError, match=message):
        cl.build_cover_letter(FakeLlm(GOOD_DRAFT), PROFILE, JOB, **kwargs)


def test_empty_profile_or_job_raises_clean_error():
    with pytest.raises(cl.CoverLetterError, match="empty"):
        cl.build_cover_letter(FakeLlm(), {}, JOB)
    with pytest.raises(cl.CoverLetterError, match="no title or description"):
        cl.build_cover_letter(FakeLlm(GOOD_DRAFT), PROFILE, {})


# --- download helper --------------------------------------------------------


def test_cover_letter_to_docx_produces_a_parsable_docx():
    text = "Dear Hiring Manager,\n\nParagraph two with details."
    data = cl.cover_letter_to_docx(text)
    assert data.startswith(b"PK")  # zip container -> valid docx
    document = Document(io.BytesIO(data))
    assert document.paragraphs[0].text == "Dear Hiring Manager,"
    assert document.paragraphs[1].text == "Paragraph two with details."


# --- storage -----------------------------------------------------------------


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "drafts.db"
    init_db(path)
    connection = get_connection(path)
    yield connection
    connection.close()


def test_generated_document_crud_and_kind_guard(conn):
    profile_id = repo.create_profile(conn, name="Jordan Sample")
    job_id = repo.upsert_job(
        conn, source="sample", external_id="sample-x", title="Senior Data Analyst", remote=False
    )
    with pytest.raises(ValueError, match="kind"):
        repo.create_generated_document(conn, profile_id=profile_id, kind="bogus", content="x")

    doc_id = repo.create_generated_document(
        conn, profile_id=profile_id, job_id=job_id, kind="cover_letter", content="v1", model="fake-model"
    )
    assert doc_id > 0
    rows = repo.list_generated_documents(conn, profile_id=profile_id, kind="cover_letter")
    assert [row["id"] for row in rows] == [doc_id]
    assert repo.list_generated_documents(conn, profile_id=profile_id, kind="resume_suggestions") == []

    latest = repo.get_latest_generated_document(
        conn, profile_id=profile_id, job_id=job_id, kind="cover_letter"
    )
    assert latest["content"] == "v1"
    assert latest["job_id"] == job_id
    assert latest["model"] == "fake-model"

    assert repo.update_generated_document_content(conn, doc_id, "v2") is True
    updated = repo.get_latest_generated_document(
        conn, profile_id=profile_id, job_id=job_id, kind="cover_letter"
    )
    assert updated["content"] == "v2"
    assert repo.update_generated_document_content(conn, 999_999, "x") is False
