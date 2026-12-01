"""Page registry — the single source of truth for the app's navigation.

Both ``app.py`` and the themed landing page (``careerpilot/pages/home.py``)
resolve the SAME ``st.Page`` instances from here: ``st.switch_page`` and
``st.page_link`` require a ``Page`` object (or a file path) — a bare url
string raises ``StreamlitPageNotFoundError`` for callable pages, so the
landing resolves pages by title through this module.
"""

from __future__ import annotations

import streamlit as st

from careerpilot.pages import chat, drafts, jobs, matches, networking, profile, tracker
from careerpilot.pages import home

__all__ = ["build_pages", "page"]


def build_pages() -> list[st.Page]:
    """The navigation order: the themed Home landing, then the feature pages."""
    return [
        st.Page(home.render, title="Home", url_path="home", icon=":material/flight:", default=True),
        st.Page(profile.render, title="Profile", url_path="profile", icon=":material/person:"),
        st.Page(jobs.render, title="Jobs", url_path="jobs", icon=":material/search:"),
        st.Page(matches.render, title="Matches", url_path="matches", icon=":material/bolt:"),
        st.Page(drafts.render, title="Drafts", url_path="drafts", icon=":material/edit_document:"),
        st.Page(tracker.render, title="Tracker", url_path="tracker", icon=":material/checklist:"),
        st.Page(networking.render, title="Networking", url_path="networking", icon=":material/groups:"),
        st.Page(chat.render, title="Chat", url_path="chat", icon=":material/chat:"),
    ]


def page(title: str) -> st.Page:
    """The registered Page instance for *title* (for switching/linking).

    Raises ``StopIteration`` when the title is not a page name — the same
    class of error the landing warns about when a target is misnamed.
    """
    return next(p for p in build_pages() if p.title == title)
