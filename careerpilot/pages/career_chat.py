"""Career Chat page: contextual career Q&A — a virtual career coach."""

from __future__ import annotations

import streamlit as st

TITLE = "Career Chat"
DESCRIPTION = (
    "Ask a virtual career coach questions about your profile, jobs and network."
)
EMPTY_STATE = (
    "No messages yet — ask a career question. Answers use your profile, "
    "saved jobs and network as context."
)


def render() -> None:
    """Render the Career Chat page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
