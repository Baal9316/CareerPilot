"""Home page: resume/LinkedIn upload and job search — the starting point."""

from __future__ import annotations

import streamlit as st

TITLE = "Home"
DESCRIPTION = "Upload your resume and search jobs to start your career journey."
EMPTY_STATE = (
    "No resume or LinkedIn profile uploaded yet — upload a PDF or DOCX, or "
    "paste your LinkedIn profile, to build your structured profile and "
    "confirm your target roles."
)
SEARCH_EMPTY_STATE = (
    "No jobs shown yet — set your filters to search. Results will be "
    "pre-filtered to your confirmed target roles."
)


def render() -> None:
    """Render the Home page placeholder (upload + job search)."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.subheader("Resume & LinkedIn upload")
    st.info(EMPTY_STATE)
    st.subheader("Job search")
    st.info(SEARCH_EMPTY_STATE)
