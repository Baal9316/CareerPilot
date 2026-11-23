"""Drafts page: cover letter generation (T12) and resume suggestions (T13).

T12 lives in the "Cover letter" tab: pick one of your saved jobs, choose a
tone (formal/warm) and length (short/standard), and generate a letter
grounded ONLY in your confirmed extracted profile and the posting. The
letter appears in an editor, saves to SQLite linked to the job, and can be
downloaded as .txt or .docx. The "Resume suggestions" tab is reserved for
task 13 (Ethan's branch) and shows a placeholder until it merges.
"""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import cover_letters, repository, state
from careerpilot.config import load_settings
from careerpilot.db import get_connection
from careerpilot.llm import LlmError, from_settings

TITLE = "Drafts"
DESCRIPTION = "Generate tailored cover letters and resume improvement suggestions."
EMPTY_STATE = (
    "No drafts yet — upload your resume and build your AI profile on the "
    "Profile page, save a job on the Jobs page, then generate a letter here."
)

#: Widget key of the editable letter text area (state lives here, not in state.py).
LETTER_EDITOR_KEY = "cover_letter_editor"

TONE_LABELS = {"Formal": "formal", "Warm": "warm"}
LENGTH_LABELS = {"Short": "short", "Standard": "standard"}


def _llm_client() -> tuple[object | None, str | None]:
    """Build the shared LLM client (None when unconfigured) and its model label."""
    settings = load_settings()
    try:
        return from_settings(settings), settings.llm_model
    except LlmError:
        return None, None


def _cover_letter_tab(conn: sqlite3.Connection, profile_id: int) -> None:
    """Pick a saved job, generate a grounded letter, then edit, save, download."""
    profile = repository.get_profile(conn, profile_id) or {}
    extracted = profile.get("extracted")
    if not extracted:
        st.info("Build your AI profile on the Profile page first — the letter is grounded only in it.")
        return
    applications = repository.list_applications(conn, profile_id=profile_id)
    if not applications:
        st.info("Save a job on the Jobs page first — the letter is written for a specific posting.")
        return

    options = {f"{app['job_title']} @ {app['job_company']}": app["job_id"] for app in applications}
    choice = st.selectbox("Job the letter is for", list(options), key="cover_letter_job_choice")
    job = repository.get_job(conn, options[choice])
    if job is None:
        st.error("The selected job is no longer available.")
        return

    # A different job invalidates any draft in the editor — clear it before
    # the letter widgets are created this run.
    if state.get_cover_letter_job_id() != job["id"]:
        state.clear_cover_letter()
        st.session_state.pop(LETTER_EDITOR_KEY, None)

    tone_label = st.selectbox("Tone", list(TONE_LABELS), key="cover_letter_tone")
    length_label = st.radio("Length", list(LENGTH_LABELS), horizontal=True, key="cover_letter_length")

    if st.button("Generate cover letter", key="generate_cover_letter"):
        client, model_label = _llm_client()
        if client is None:
            st.error("The LLM is not configured — check LLM_BASE_URL, LLM_MODEL and LLM_API_KEY in .env.")
        else:
            try:
                draft = cover_letters.build_cover_letter(
                    client,
                    extracted,
                    job,
                    tone=TONE_LABELS[tone_label],
                    length=LENGTH_LABELS[length_label],
                )
            except (LlmError, cover_letters.CoverLetterError) as exc:
                st.error(str(exc))
            else:
                doc_id = repository.create_generated_document(
                    conn,
                    profile_id=profile_id,
                    job_id=job["id"],
                    kind="cover_letter",
                    content=draft.letter,
                    model=model_label,
                )
                state.set_cover_letter_job_id(job["id"])
                state.set_cover_letter_items(draft.used_resume_items)
                state.set_cover_letter_document_id(doc_id)
                # Set the widget state BEFORE the text area is instantiated
                # so the fresh letter shows on this very run.
                st.session_state[LETTER_EDITOR_KEY] = draft.letter
                st.success("Cover letter generated and saved to SQLite.")

    edited = st.text_area("Cover letter", height=340, key=LETTER_EDITOR_KEY)
    if not edited:
        st.caption("Pick a job above and press Generate cover letter to start.")
        return

    col_save, col_txt, col_docx = st.columns(3)
    with col_save:
        if st.button("Save edited version", key="save_cover_letter"):
            doc_id = state.get_cover_letter_document_id()
            if doc_id and repository.update_generated_document_content(conn, doc_id, edited):
                st.toast("Saved the edited version to SQLite.")
            else:
                repository.create_generated_document(
                    conn,
                    profile_id=profile_id,
                    job_id=job["id"],
                    kind="cover_letter",
                    content=edited,
                )
                st.toast("Saved as a new draft.")
    with col_txt:
        st.download_button(
            "Download .txt",
            data=edited.encode("utf-8"),
            file_name=f"cover-letter-{job['id']}.txt",
            mime="text/plain",
            key="download_letter_txt",
        )
    with col_docx:
        st.download_button(
            "Download .docx",
            data=cover_letters.cover_letter_to_docx(edited),
            file_name=f"cover-letter-{job['id']}.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            key="download_letter_docx",
        )

    items = state.get_cover_letter_items()
    if items:
        st.subheader("Resume items this letter used")
        st.write(" • ".join(items))


def _resume_suggestions_tab() -> None:
    """Placeholder for task 13 (Ethan's open PR); replaced when it merges."""
    st.info(
        "Resume improvement suggestions land with task 13 (Ethan's PR) — "
        "this tab lights up once it merges."
    )


def render() -> None:
    """Render the Drafts page: cover-letter tab (T12), suggestions tab (T13)."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    tab_letter, tab_suggestions = st.tabs(["Cover letter", "Resume suggestions"])
    with tab_letter:
        profile_id = state.get_current_profile_id()
        if profile_id is None:
            st.info(EMPTY_STATE)
            return
        conn = get_connection()
        try:
            _cover_letter_tab(conn, profile_id)
        except sqlite3.OperationalError:
            st.info("The database is not ready yet — upload a resume on the Profile page first.")
        finally:
            conn.close()
    with tab_suggestions:
        _resume_suggestions_tab()
