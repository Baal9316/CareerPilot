"""Jobs page: search and filters."""

from __future__ import annotations

import streamlit as st

TITLE = "Jobs"
DESCRIPTION = "Search and filter job postings."
EMPTY_STATE = "No jobs to show yet — set your filters and search to find matching postings."


def render() -> None:
    """Render the Jobs page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
