"""CareerPilot — Streamlit entry point and multipage navigation."""

from __future__ import annotations

import streamlit as st

from careerpilot import state
from careerpilot.pages import chat, drafts, jobs, matches, networking, profile, tracker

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
        st.sidebar.caption("Upload your resume on the Profile page to get started.")


def main() -> None:
    """Build the multipage app and run the selected page."""
    pages = [
        st.Page(profile.render, title="Profile", url_path="profile", icon=":material/person:", default=True),
        st.Page(jobs.render, title="Jobs", url_path="jobs", icon=":material/search:"),
        st.Page(matches.render, title="Matches", url_path="matches", icon=":material/bolt:"),
        st.Page(drafts.render, title="Drafts", url_path="drafts", icon=":material/edit_document:"),
        st.Page(tracker.render, title="Tracker", url_path="tracker", icon=":material/checklist:"),
        st.Page(networking.render, title="Networking", url_path="networking", icon=":material/groups:"),
        st.Page(chat.render, title="Chat", url_path="chat", icon=":material/chat:"),
    ]
    nav = st.navigation(pages)
    _render_sidebar_status()
    nav.run()


if __name__ == "__main__":
    main()
