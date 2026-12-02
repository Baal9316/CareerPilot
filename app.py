"""CareerPilot — Streamlit entry point and multipage navigation.

Run with ``streamlit run app.py`` (Home.py is an alias entrypoint). The
themed look (sky, clouds, plane) is applied once here so every page shares
it. Navigation lives in a navy TOP BAR (the sidebar is hidden), one text
link per page plus a profile-status chip. Both the bar and the app's page
registry come from :func:`careerpilot.navigation.build_pages`, so the
``st.Page`` instances the links switch to are exactly the registered ones
(``st.switch_page`` requires the real Page objects for callable pages).
"""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import repository, state
from careerpilot.db import get_connection, init_db
from careerpilot.navigation import build_pages
from theme import apply_theme, logo_svg

st.set_page_config(page_title="CareerPilot", page_icon="✈️", layout="wide")

# One shared injection: all pages get the sky/clouds/plane look.
apply_theme()


def _render_topbar(pages: list[st.Page]) -> None:
    """Navy top bar: brand and one link per page (replaces the sidebar).

    The last column is spacing only; the "Profile loaded (id N)" chip that
    used to sit there was removed (it exposed an internal database id).
    """
    n = len(pages)
    cols = st.columns([1.15] + [1.0] * n + [1.6], gap="small", vertical_alignment="center")
    with cols[0]:
        st.markdown(
            f'<div class="cp-brand">{logo_svg(38, fill="#ffffff", shade="#c7daf2")}'
            "<span>CareerPilot</span></div>",
            unsafe_allow_html=True,
        )
    for col, page in zip(cols[1 : 1 + n], pages):
        with col:
            if st.button(
                page.title, key=f"topnav_{page.url_path}", use_container_width=True
            ):
                st.switch_page(page)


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
    """Restore a saved profile, draw the top bar, run the selected page."""
    _restore_saved_profile()  # reopen the most recent profile across refreshes
    pages = build_pages()
    nav = st.navigation(pages, position="hidden")
    _render_topbar(pages)
    nav.run()


if __name__ == "__main__":
    main()
