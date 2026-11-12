"""Matched Jobs page: resume-to-job matching with explanations."""

from __future__ import annotations

import streamlit as st

TITLE = "Matched Jobs"
DESCRIPTION = "See how well each job matches your profile, with explanations and gaps."
EMPTY_STATE = (
    "No matches yet — select a job to see how well it matches your profile, "
    "what qualifies you for it tab and what gaps remain."
)


def render() -> None:
    """Render the Matched Jobs page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
