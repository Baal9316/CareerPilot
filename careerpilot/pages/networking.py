"""Networking page: contacts, meetings, follow-ups and outreach."""

from __future__ import annotations

import streamlit as st

TITLE = "Networking"
DESCRIPTION = "Contacts, meetings, follow-up emails and outreach suggestions."
EMPTY_STATE = (
    "No contacts yet — add someone via a LinkedIn profile PDF or pasted text "
    "(the app never scrapes LinkedIn), then log meetings, follow-ups and "
    "outreach suggestions here."
)


def render() -> None:
    """Render the Networking page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
