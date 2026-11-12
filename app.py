"""CareerPilot — Streamlit entry point and multipage navigation."""

from __future__ import annotations

import streamlit as st

from careerpilot import state
from careerpilot.pages import (
    application_tracker,
    career_chat,
    cover_letters,
    home,
    matched_jobs,
    networking,
    resume_improvement,
)

st.set_page_config(page_title="CareerPilot", page_icon="🧭", layout="wide")


def _render_sidebar_status() -> None:
    """Shared sidebar block showing whether a profile is loaded.

    Reads session state only through ``careerpilot.state`` — pages never
    touch ``st.session_state`` directly.
    """
    if state.has_profile():
        st.sidebar.success(f"Profile loaded (id {state.get_current_profile_id()})")
    else:
        st.sidebar.warning("No profile loaded")
        st.sidebar.caption("Upload your resume on Home to get started.")


def main() -> None:
    """Build the multipage app and run the selected page."""
    pages = [
        st.Page(home.render, title="Home", url_path="home", icon=":material/home:", default=True),
        st.Page(resume_improvement.render, title="Resume Improvement", url_path="resume-improvement", icon=":material/edit_note:"),
        st.Page(cover_letters.render, title="Cover Letters", url_path="cover-letters", icon=":material/mail:"),
        st.Page(matched_jobs.render, title="Matched Jobs", url_path="matched-jobs", icon=":material/bolt:"),
        st.Page(application_tracker.render, title="Application Tracker", url_path="application-tracker", icon=":material/checklist:"),
        st.Page(career_chat.render, title="Career Chat", url_path="career-chat", icon=":material/chat:"),
        st.Page(networking.render, title="Networking", url_path="networking", icon=":material/groups:"),
    ]
    nav = st.navigation(pages)
    _render_sidebar_status()
    nav.run()


if __name__ == "__main__":
    main()
