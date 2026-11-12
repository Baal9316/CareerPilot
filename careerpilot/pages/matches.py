"""Matches page: resume-to-job compatibility scores and explanations."""

from __future__ import annotations

import streamlit as st

TITLE = "Matches"
DESCRIPTION = "See how well your resume matches each job, with an explanation."
EMPTY_STATE = (
    "No matches yet — upload a resume and select a job to see your "
    "compatibility score and what qualifies you for it."
)


def render() -> None:
    """Render the Matches page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
