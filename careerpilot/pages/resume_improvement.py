"""Resume Improvement page: resume improvement suggestions."""

from __future__ import annotations

import streamlit as st

TITLE = "Resume Improvement"
DESCRIPTION = "Suggestions to improve your resume, grounded only in your actual experience."
EMPTY_STATE = (
    "No suggestions yet — resume improvement suggestions grounded in your "
    "resume will appear here."
)


def render() -> None:
    """Render the Resume Improvement page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
