"""Matches page: resume-to-job compatibility scores and explanations (T11)."""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import jobdata, llm, matching, repository, state
from careerpilot.config import load_settings
from careerpilot.db import get_connection
from careerpilot.llm import LlmError
from careerpilot.ui_ai import WAIT_NOTE, AiProgress, ai_button, reenable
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


def _job_label(job: dict) -> str:
    """Readable picker label (no internal ids)."""
    label = f"{job['title']} @ {job.get('company') or 'unknown company'}"
    if job.get("location"):
        label += f" ({job['location']})"
    return label


def _default_index(job_ids: list[int]) -> int:
    """Start on the job picked with "Select this job" on the Jobs page, if any."""
    selected = state.get_selected_job()
    if selected and selected.get("id") in job_ids:
        return job_ids.index(selected["id"])
    return 0


def _run_match(conn: sqlite3.Connection, resume: dict, profile: dict, job: dict) -> None:
    """One AI match with a progress bar; stores the verdict."""
    client, model_label = _llm_client()
    progress = AiProgress("Reading your resume and the job…")
    try:
        progress.step("Scoring the match… this usually takes 20–60 seconds.", 0.3)
        with st.spinner(WAIT_NOTE):
            result = matching.match_resume_to_job(
                client,
                resume["raw_text"] or "",
                job["title"],
                job["description"] or "",
                extracted=(profile.get("extracted") or None),
                model_label=model_label,
            )
        progress.step("Saving the result…", 0.9)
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
    finally:
        progress.close()


def render() -> None:
    """Render the Matches page: pick a job, run the match on request, explain it.

    The AI match runs only when the user clicks "Run match" — it used to run
    on every page load and every interaction (20-90 s of a blank page each
    time). A stored result for the chosen job is shown straight away.
    """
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
        jobs_by_id = {job["id"]: job for job in job_rows}
        job_ids = list(jobs_by_id)
        chosen = st.selectbox(
            "Job to match against",
            job_ids,
            index=_default_index(job_ids),
            format_func=lambda job_id: _job_label(jobs_by_id[job_id]),
        )
        job = jobs_by_id[chosen]
        state.set_selected_job(job)  # keep the cross-page selection in sync

        slot, requested = ai_button("match", "Run match", "run_match_btn", "Matching…")
        if requested:
            try:
                _run_match(conn, resume, profile, job)
            finally:
                state.clear_ai_run("match")
            reenable(slot, "match", "Re-run match", "run_match_btn")
        verdict = repository.get_match(conn, resume_id=resume["id"], job_id=job["id"])
    except sqlite3.OperationalError:
        st.info("The database is not ready yet — upload a resume on the Profile page first.")
        return
    finally:
        conn.close()

    if verdict is None:
        st.info("Not scored yet — press **Run match** to compare your resume with this job.")
        return
    if not requested:
        st.caption("Showing your saved result for this job — press Run match to refresh it.")

    score = int(verdict["score"] or 0)
    st.metric("Compatibility score", f"{score}/100")
    st.progress(score / 100)

    st.subheader("Matching qualifications")
    matched, missing = verdict["matched_skills"], verdict["missing_skills"]
    st.markdown(md_safe(", ".join(matched) if matched else "None found yet."))
    st.subheader("Missing skills")
    st.markdown(md_safe(", ".join(missing) if missing else "None — great fit!"))

    st.subheader("Why this score?")
    st.markdown(md_safe(verdict.get("explanation") or ""))

    model = verdict.get("model")
    reviewer = f"the LLM ({model})" if model else "an automated keyword estimate"
    st.caption(f"Advisory estimate produced by {reviewer}. Scores and AI drafts are advisory — review before use.")
