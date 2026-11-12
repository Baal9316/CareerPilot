"""Networking page: contacts, meetings and follow-ups."""

from __future__ import annotations

import streamlit as st

TITLE = "Networking"
DESCRIPTION = "Keep track of contacts, meetings and follow-ups."
EMPTY_STATE = (
    "No contacts yet — add the people you have reached out to and their "
    "meetings and follow-up reminders will appear here."
)


def render() -> None:
    """Render the Networking page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
