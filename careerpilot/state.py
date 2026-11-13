"""Shared state for CareerPilot — the only module that touches st.session_state.

All pages and the sidebar read and write the current profile and the
selected job through this module, so the session keys stay consistent and
defaults live in one place.
"""

from __future__ import annotations

import streamlit as st

#: st.session_state key storing the id of the loaded profile (None = none loaded).
CURRENT_PROFILE_ID_KEY = "current_profile_id"

#: st.session_state key storing the job selected on the Jobs/Matches pages.
SELECTED_JOB_KEY = "selected_job"


def get_current_profile_id() -> int | None:
    """Return the loaded profile id, or None when no profile is loaded."""
    return st.session_state.get(CURRENT_PROFILE_ID_KEY)


def set_current_profile_id(profile_id: int | None) -> None:
    """Remember the loaded profile id; pass None to clear it."""
    st.session_state[CURRENT_PROFILE_ID_KEY] = profile_id


def has_profile() -> bool:
    """True when a profile id is set (drives the shared sidebar indicator)."""
    return get_current_profile_id() is not None


def get_selected_job() -> dict | None:
    """Return the job selected on the Jobs/Matches pages, or None."""
    return st.session_state.get(SELECTED_JOB_KEY)


def set_selected_job(job: dict | None) -> None:
    """Remember the selected job; pass None to clear the selection."""
    st.session_state[SELECTED_JOB_KEY] = job


# --- processed-upload bookkeeping -------------------------------------------


_PROCESSED_UPLOADS_KEY = "processed_resume_uploads"


def is_resume_upload_processed(file_id: str) -> bool:
    """True when this resume upload was already extracted and stored."""
    return file_id in st.session_state.get(_PROCESSED_UPLOADS_KEY, ())


def mark_resume_upload_processed(file_id: str) -> None:
    """Remember an upload so the next rerun does not store it again."""
    processed = st.session_state.setdefault(_PROCESSED_UPLOADS_KEY, set())
    processed.add(file_id)
