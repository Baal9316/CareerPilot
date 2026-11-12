"""Drafts page: generated cover letters and resume suggestions."""

from __future__ import annotations

import streamlit as st

TITLE = "Drafts"
DESCRIPTION = "Generate cover letters and resume improvement suggestions."
EMPTY_STATE = (
    "No drafts yet — generated cover letters and resume suggestions will "
    "appear here once you pick a job and a resume."
)


def render() -> None:
    """Render the Drafts page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
