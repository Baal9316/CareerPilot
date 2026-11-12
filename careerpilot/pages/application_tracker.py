"""Application Tracker page: saved applications and their statuses."""

from __future__ import annotations

import streamlit as st

TITLE = "Application Tracker"
DESCRIPTION = "Track saved jobs as they move from saved to applied to offer."
EMPTY_STATE = (
    "No applications yet — saved jobs will move through the statuses "
    "saved, applied, interviewing, offer and rejected here."
)


def render() -> None:
    """Render the Application Tracker page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
