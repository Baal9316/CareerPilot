"""Drafts page: cover letter generation (T12) and resume suggestions (T13).

T12 lives in the "Cover letter" tab: pick one of your saved jobs, choose a
tone (formal/warm) and length (short/standard), and generate a letter
grounded ONLY in your confirmed extracted profile and the posting. The
letter appears in an editor, saves to SQLite linked to the job, and can be
downloaded as .txt or .docx.

T13 lives in the "Resume suggestions" tab: pick one of your saved jobs and
generate bullet rewrites that use the posting's language, reordering advice,
and keywords the resume already supports — with a deterministic factuality
check that flags any number, employer or tool the resume text does not
contain. Anything the profile genuinely lacks is listed separately as a
"Gap — add only if true for you".
"""

from __future__ import annotations

import json
import sqlite3

import streamlit as st

from careerpilot import cover_letters, repository, suggestions, state
from careerpilot.config import load_settings
from careerpilot.db import get_connection, init_db
from careerpilot.llm import LlmError, from_settings
from careerpilot.suggestions import (
    ImprovementSet,
    SuggestionsError,
    check_suggestion_factuality,
)
from careerpilot.ui_text import md_safe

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


# --- generate buttons: disabled while working, with a progress bar -------------
#
# Each generation is one slow LLM call (often 30-90 s). The click only records
# the request (on_click); the work then runs with the button shown disabled so
# a second click cannot restart it, and the button is re-enabled afterwards.
# If the run is interrupted, `finally` clears the request.

_BUSY_LABELS = {
    "cover_letter": "Writing your cover letter…",
    "resume_suggestions": "Writing your suggestions…",
}


def _generate_button(kind: str, label: str, key: str) -> tuple[object, bool]:
    """Show the Generate button (disabled while a requested run is in progress).

    Returns the button's slot and whether a requested generation should run now.
    """
    slot = st.empty()
    requested = state.is_draft_generation_requested(kind)
    if requested:
        slot.button(_BUSY_LABELS[kind], key=f"{key}_busy", disabled=True)
    else:
        slot.button(label, key=key, on_click=state.request_draft_generation, args=(kind,))
    return slot, requested


def _reenable_button(slot, kind: str, label: str, key: str) -> None:
    slot.button(label, key=key, on_click=state.request_draft_generation, args=(kind,))


class _Progress:
    """A progress bar plus spinner text for one slow AI call; removed when done."""

    def __init__(self, first_step: str) -> None:
        self._bar = st.progress(0.05, text=first_step)

    def step(self, text: str, done: float) -> None:
        self._bar.progress(done, text=text)

    def close(self) -> None:
        self._bar.empty()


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

    # A different job (or a fresh session) gets that job's most recent saved
    # letter in the editor — before, saved letters never came back after a
    # refresh or page switch. Set before the text area is created this run.
    restored = False
    if state.get_cover_letter_job_id() != job["id"]:
        state.clear_cover_letter()
        st.session_state.pop(LETTER_EDITOR_KEY, None)
        saved = repository.get_latest_generated_document(
            conn, profile_id=profile_id, job_id=job["id"], kind="cover_letter"
        )
        state.set_cover_letter_job_id(job["id"])
        if saved is not None:
            state.set_cover_letter_document_id(saved["id"])
            st.session_state[LETTER_EDITOR_KEY] = saved["content"]
            restored = True

    tone_label = st.selectbox("Tone", list(TONE_LABELS), key="cover_letter_tone")
    length_label = st.radio("Length", list(LENGTH_LABELS), horizontal=True, key="cover_letter_length")

    slot, requested = _generate_button("cover_letter", "Generate cover letter", "generate_cover_letter")
    if requested:
        try:
            _generate_cover_letter(conn, profile_id, extracted, job, tone_label, length_label)
            restored = False
        finally:
            state.clear_draft_generation("cover_letter")
        _reenable_button(slot, "cover_letter", "Generate cover letter", "generate_cover_letter")

    if restored:
        st.caption("Showing your most recent saved letter for this job — generate again for a new one.")
    _letter_editor(conn, profile_id, job)


def _generate_cover_letter(
    conn: sqlite3.Connection, profile_id: int, extracted: dict, job: dict, tone_label: str, length_label: str
) -> None:
    """One cover-letter generation with a progress bar; puts the letter in the editor."""
    client, model_label = _llm_client()
    if client is None:
        st.error("The LLM is not configured — check LLM_BASE_URL, LLM_MODEL and LLM_API_KEY in .env.")
        return
    progress = _Progress("Reading your profile and the job…")
    try:
        progress.step("Writing your cover letter… this usually takes 30–90 seconds.", 0.3)
        with st.spinner("The AI is writing — please wait, clicking again is not needed."):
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
                return
        progress.step("Saving the draft…", 0.9)
        doc_id = repository.create_generated_document(
            conn,
            profile_id=profile_id,
            job_id=job["id"],
            kind="cover_letter",
            content=draft.letter,
            model=model_label,
        )
    finally:
        progress.close()
    state.set_cover_letter_job_id(job["id"])
    state.set_cover_letter_items(draft.used_resume_items)
    state.set_cover_letter_document_id(doc_id)
    # Set the widget state BEFORE the text area is instantiated
    # so the fresh letter shows on this very run.
    st.session_state[LETTER_EDITOR_KEY] = draft.letter
    st.success("Cover letter generated and saved — it is in the editor below.")


def _letter_editor(conn: sqlite3.Connection, profile_id: int, job: dict) -> None:
    """The editable letter with save and download buttons."""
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
        st.markdown(md_safe(" • ".join(items)))


# --- T13: resume improvement suggestions -------------------------------------


def _render_improvements(profile: dict, result: ImprovementSet) -> None:
    """Render one improvement set + run the factuality check on rewrites."""
    if result.summary:
        st.markdown(md_safe(result.summary))
    if result.bullet_rewrites:
        st.subheader("Bullet rewrites (using the job's language)")
        for rewrite in result.bullet_rewrites:
            col_original, col_rewritten = st.columns(2)
            with col_original:
                st.markdown("**Original**")
                st.markdown(md_safe(rewrite.original))
            with col_rewritten:
                st.markdown("**Suggested rewrite**")
                st.markdown(md_safe(rewrite.rewritten))
                if rewrite.note:
                    st.caption(rewrite.note)
            for flag in check_suggestion_factuality(
                rewrite.rewritten, profile.get("raw_resume_text") or "", profile.get("extracted")
            ):
                st.warning(md_safe(f"Factuality flag — {flag}"))
    if result.stated_keywords:
        st.subheader("Keywords you already support (consider stating them)")
        st.pills(
            "Stated keywords",
            options=result.stated_keywords,
            selection_mode="multi",
            disabled=True,
            key="kw_pills",
        )
    if result.reordering_advice:
        st.subheader("Reordering advice")
        for advice in result.reordering_advice:
            st.markdown(md_safe(f"- {advice}"))
    if result.gaps:
        st.subheader("Gaps — add only if true for you")
        for gap in result.gaps:
            st.markdown(md_safe(f"- {gap}"))
        st.caption(
            "Gaps are suggestions for things the profile does not currently "
            "claim — they are not resume facts and are excluded from the "
            "factuality check by design."
        )


def _latest_saved(conn: sqlite3.Connection, profile_id: int, job_id: int) -> ImprovementSet | None:
    """The most recently stored suggestion set for this job, or None."""
    doc = repository.get_latest_generated_document(
        conn, profile_id=profile_id, job_id=job_id, kind="resume_suggestions"
    )
    if doc is None:
        return None
    try:
        return ImprovementSet.model_validate(json.loads(doc["content"]))
    except (TypeError, ValueError):
        return None


def _run_generation(conn: sqlite3.Connection, profile_id: int, job: dict) -> None:
    """Generate resume suggestions for the chosen saved job and render them."""
    profile = repository.get_profile(conn, profile_id) or {}
    resume_text = profile.get("raw_resume_text") or ""
    if not resume_text.strip():
        st.error("No resume text on file — upload a resume on the Profile page first.")
        return
    progress = _Progress("Comparing your resume with the job…")
    try:
        progress.step("Writing your suggestions… this usually takes 30–90 seconds.", 0.3)
        with st.spinner("The AI is writing — please wait, clicking again is not needed."):
            try:
                llm = from_settings()
                result = suggestions.generate_improvements(
                    llm,
                    resume_text,
                    job.get("title") or "",
                    job.get("description") or "",
                    profile.get("extracted"),
                    model_label=getattr(llm, "model", None),
                )
            except (LlmError, SuggestionsError) as exc:
                st.error(str(exc))
                return
        progress.step("Saving the draft…", 0.9)
        repository.create_generated_document(
            conn,
            profile_id=profile_id,
            job_id=job.get("id"),
            kind="resume_suggestions",
            content=json.dumps(result.model_dump(), indent=2),
            model=result.model,
        )
        conn.commit()
    finally:
        progress.close()
    st.success("Saved to your drafts.")
    _render_improvements(profile, result)


def _resume_suggestions_tab(conn: sqlite3.Connection, profile_id: int) -> None:
    """Pick a saved job, generate improvements, re-show the latest draft."""
    applications = repository.list_applications(conn, profile_id=profile_id)
    if not applications:
        st.info(
            "No saved jobs yet — save one on the Jobs or Tracker page, then "
            "come back to generate resume suggestions for it."
        )
        return
    # Options are keyed by JOB id: the old code keyed them by application id
    # and then looked that number up as a job id, so suggestions were built
    # for the wrong job (or failed) whenever the two ids differed.
    labels = {
        app["job_id"]: f"{app['job_title']} — {app['job_company'] or 'unknown company'} ({app['status']})"
        for app in applications
    }
    chosen = st.selectbox("Saved job", options=list(labels), format_func=lambda job_id: labels[job_id])
    if chosen is None:
        return
    slot, requested = _generate_button(
        "resume_suggestions", "Generate resume suggestions", "generate_suggestions_btn"
    )
    if requested:
        try:
            job = repository.get_job(conn, chosen)
            if job is None:
                st.error("That job is no longer in the database.")
            else:
                _run_generation(conn, profile_id, job)
        finally:
            state.clear_draft_generation("resume_suggestions")
        _reenable_button(slot, "resume_suggestions", "Generate resume suggestions", "generate_suggestions_btn")
    else:
        # Re-show the most recent draft for the chosen job so the results
        # survive reruns (page switches, widget tweaks) without regenerating.
        saved = _latest_saved(conn, profile_id, chosen)
        if saved is not None:
            profile = repository.get_profile(conn, profile_id) or {}
            st.caption("Showing your most recent suggestions for this job — regenerate to refresh.")
            _render_improvements(profile, saved)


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
        profile_id = state.get_current_profile_id()
        if profile_id is None:
            st.info(EMPTY_STATE)
            return
        init_db()
        conn = get_connection()
        try:
            _resume_suggestions_tab(conn, profile_id)
        except sqlite3.OperationalError:
            st.info("The database is not ready yet — upload a resume on the Profile page first.")
        finally:
            conn.close()
