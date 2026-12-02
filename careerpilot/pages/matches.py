"""Matches page: resume-to-job compatibility scores and explanations (T11)."""

from __future__ import annotations

import html
import sqlite3

import streamlit as st

from careerpilot import jobdata, llm, matching, repository, state
from careerpilot.config import load_settings
from careerpilot.db import get_connection
from careerpilot.llm import LlmError
from careerpilot.ui_text import md_safe

TITLE = "Matches"
DESCRIPTION = "See how well your resume matches each job, with an explanation."
EMPTY_STATE = (
    "Upload your resume on the Profile page first, then pick a job here to "
    "see your compatibility score, matching qualifications and missing skills."
)


def _llm_client() -> tuple[object | None, str | None]:
    """Build the shared LLM client (None when unconfigured) and its model label."""
    settings = load_settings()
    try:
        return llm.from_settings(settings), settings.llm_model
    except LlmError:
        return None, None


def render() -> None:
    """Render the Matches page: pick a job, score the latest resume, explain it."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    profile_id = state.get_current_profile_id()
    if profile_id is None:
        st.info(EMPTY_STATE)
        return

    conn = get_connection()
    try:
        job_rows = repository.list_jobs(conn)
        if not job_rows:
            # Seed the curated sample dataset (T07) so matching works out of the box.
            sample = jobdata.load_sample_jobs()
            if sample:
                jobdata.store_jobs(conn, sample)
                job_rows = repository.list_jobs(conn)
        if not job_rows:
            st.info("No job postings available yet — the curated sample dataset will appear once it is seeded.")
            return

        resume = repository.get_latest_resume(conn, profile_id=profile_id)
        if resume is None:
            st.info("Upload a resume on the Profile page first, then come back to see matches.")
            return

        profile = repository.get_profile(conn, profile_id) or {}
        options = {
            f"{job['id']} — {job['title']} @ {job['company']}": job for job in job_rows
        }
        choice = st.selectbox("Job to match against", list(options))
        job = options[choice]
        state.set_selected_job(job)  # keep the cross-page selection in sync

        client, model_label = _llm_client()
        result = matching.match_resume_to_job(
            client,
            resume["raw_text"] or "",
            job["title"],
            job["description"] or "",
            extracted=(profile.get("extracted") or None),
            model_label=model_label,
        )
        repository.create_or_update_match(
            conn,
            resume_id=resume["id"],
            job_id=job["id"],
            score=result.score,
            matched_skills=result.matched_skills,
            missing_skills=result.missing_skills,
            explanation=result.explanation,
            model=result.model,
        )
    except sqlite3.OperationalError as exc:
        st.info("The database is not ready yet — upload a resume on the Profile page first.")
        return
    finally:
        conn.close()

    st.metric("Compatibility score", f"{result.score}/100")
    st.progress(result.score / 100)

    st.subheader("Matching qualifications")
    if result.matched_skills:
        chips = " ".join(
            f'<span class="cp-chip match">{html.escape(skill)}</span>' for skill in result.matched_skills
        )
        st.markdown(chips, unsafe_allow_html=True)
    else:
        st.write("None found yet.")
    st.subheader("Missing skills")
    if result.missing_skills:
        chips = " ".join(
            f'<span class="cp-chip miss">{html.escape(skill)}</span>' for skill in result.missing_skills
        )
        st.markdown(chips, unsafe_allow_html=True)
    else:
        st.write("None — great fit!")

    st.subheader("Why this score?")
    st.markdown(md_safe(result.explanation))

    reviewer = "the LLM (Qwen3.6-35B-A3B)" if result.source == "llm" else "an automated keyword estimate"
    st.caption(f"Advisory estimate produced by {reviewer}. Scores and AI drafts are advisory — review before use.")
