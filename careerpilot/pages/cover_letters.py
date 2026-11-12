"""Cover Letters page: tailored cover letter building."""

from __future__ import annotations

import streamlit as st

TITLE = "Cover Letters"
DESCRIPTION = "Build tailored cover letter drafts grounded in your resume."
EMPTY_STATE = (
    "No drafts yet — cover letter drafts grounded in your resume will "
    "appear here."
)


def render() -> None:
    """Render the Cover Letters page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
