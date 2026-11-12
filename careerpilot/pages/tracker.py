"""Tracker page: saved applications and their statuses."""

from __future__ import annotations

import streamlit as st

TITLE = "Tracker"
DESCRIPTION = "Track saved applications and update their status."
EMPTY_STATE = (
    "No applications tracked yet — save a job from the Jobs or Matches page "
    "to start tracking its status here."
)


def render() -> None:
    """Render the Tracker page placeholder."""
    st.title(TITLE)
    st.caption(DESCRIPTION)
    st.info(EMPTY_STATE)
