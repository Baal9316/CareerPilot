"""Chat page: contextual career Q&A."""

from __future__ import annotations

import streamlit as st

TITLE = "Chat"
DESCRIPTION = "Ask questions about your profile, matches and next steps."
EMPTY_STATE = (
    "No messages yet — ask a career question about your resume, a job match, "
    "or what to improve on."
)


def render() -> None:
    """Render the Chat page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
