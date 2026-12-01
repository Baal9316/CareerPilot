"""CareerPilot — Streamlit entry point and multipage navigation.

Run with ``streamlit run app.py`` (Home.py is an alias entrypoint). The
themed look (sky, clouds, plane) is applied once here so every page shares
it; the navigation is built from :func:`careerpilot.navigation.build_pages`
— the same registry the Home landing resolves its buttons from.
"""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import repository, state
from careerpilot.db import get_connection, init_db
from careerpilot.navigation import build_pages
from theme import apply_theme

st.set_page_config(page_title="CareerPilot", page_icon="✈️", layout="wide")

# One shared injection: all pages get the sky/clouds/plane look.
apply_theme()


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


def _restore_saved_profile() -> None:
    """Reopen the most recent saved profile when this session has none.

    Without this, a page refresh or app restart showed "No profile loaded"
    everywhere and the next resume upload created a duplicate profile,
    leaving the AI profile and saved jobs behind on the old one.
    """
    if state.has_profile():
        return
    try:
        init_db()
        conn = get_connection()
        try:
            latest = repository.get_latest_profile(conn)
        finally:
            conn.close()
    except sqlite3.Error:
        return  # no usable database yet — the pages explain what to do
    if latest is not None:
        state.set_current_profile_id(latest["id"])


def main() -> None:
    """Build the multipage app and run the selected page."""
    _restore_saved_profile()
    nav = st.navigation(build_pages())
    nav.run()
    _render_sidebar_status()


if __name__ == "__main__":
    main()
