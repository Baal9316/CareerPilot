"""Profile page: resume upload and extracted profile."""

from __future__ import annotations

import streamlit as st

TITLE = "Profile"
DESCRIPTION = "Upload your resume and review your extracted profile."
EMPTY_STATE = (
    "No resume uploaded yet — upload a PDF or DOCX and your extracted "
    "profile will appear here."
)


def render() -> None:
    """Render the Profile page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
