"""Profile page: resume upload, text extraction and profile storage."""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import parsing, repository, state
from careerpilot.db import get_connection, init_db

TITLE = "Profile"
DESCRIPTION = "Upload your resume and review your extracted profile."
PREVIEW_LIMIT = 2000
EMPTY_STATE = (
    "No resume uploaded yet — upload a PDF or DOCX and your extracted "
    "profile will appear here."
)


def _upload_key(uploaded) -> str:
    """Stable session key for a resume upload (file_id, falling back to name+size)."""
    file_id = getattr(uploaded, "file_id", None)
    if file_id:
        return f"resume:{file_id}"
    return f"resume:{uploaded.name}:{len(uploaded.getvalue())}"


def _store_upload(uploaded) -> tuple[int, str]:
    """Extract text and persist profile + resume; returns (profile_id, text)."""
    kind = parsing.file_type(uploaded.name)
    if kind is None:
        raise ValueError("Unsupported file type — upload a .pdf or .docx resume.")
    text = parsing.extract_text(uploaded.name, uploaded.getvalue())
    parser = "pymupdf" if kind == "pdf" else "python-docx"
    init_db()  # idempotent; also runs the v1->v2 migration on old databases
    conn = get_connection()
    try:
        profile_id = state.get_current_profile_id()
        if profile_id is None or repository.get_profile(conn, profile_id) is None:
            profile_id = repository.create_profile(conn, raw_resume_text=text)
        else:
            repository.update_profile(conn, profile_id, raw_resume_text=text)
        repository.create_resume(
            conn,
            profile_id=profile_id,
            filename=uploaded.name,
            file_type=kind,
            raw_text=text,
            parser=parser,
        )
    finally:
        conn.close()
    return profile_id, text


def _profile_summary() -> None:
    """Show the loaded profile and upload history when nothing new is pending."""
    profile_id = state.get_current_profile_id()
    if profile_id is None:
        st.info(EMPTY_STATE)
        return
    conn = get_connection()
    try:
        profile = repository.get_profile(conn, profile_id)
        uploads = repository.list_resumes(conn, profile_id=profile_id)
    except sqlite3.OperationalError:  # database not initialized yet in this environment
        profile, uploads = None, []
    finally:
        conn.close()
    if profile is not None:
        st.success(f"Loaded profile #{profile['id']} ({len(uploads)} resume upload(s)).")
        if uploads:
            st.caption(f"Latest upload: {uploads[0]['filename']} ({uploads[0]['parser']})")
    else:
        st.info(EMPTY_STATE)


def _preview(uploaded) -> str:
    """Re-extract text for the preview pane (stateless, no side effects)."""
    try:
        return parsing.extract_text(uploaded.name, uploaded.getvalue())
    except Exception:
        return ""  # corrupt upload — the store path already surfaced the error


def render() -> None:
    """Render the Profile page: uploader, extraction preview and stored state."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    uploaded = st.file_uploader("Upload your resume (PDF or DOCX)", type=["pdf", "docx"])
    if uploaded is None:
        _profile_summary()
        return

    key = _upload_key(uploaded)
    if not state.is_resume_upload_processed(key):
        try:
            profile_id, _ = _store_upload(uploaded)
            state.set_current_profile_id(profile_id)
            state.mark_resume_upload_processed(key)
            st.success(f"Resume stored for profile #{profile_id}.")
        except ValueError as exc:
            st.error(str(exc))
        except Exception as exc:  # corrupt file or storage failure — surface, don't crash
            st.error(f"Could not process the resume: {type(exc).__name__}: {exc}")

    st.subheader("Extracted text")
    preview = _preview(uploaded)
    st.text(preview[:PREVIEW_LIMIT] if preview else "(no text extracted)")
    if not preview:
        st.warning(
            "No extractable text was found — image-based (scanned) PDFs need "
            "OCR, which is planned. The upload was still stored."
        )
