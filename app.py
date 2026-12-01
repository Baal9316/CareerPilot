"""CareerPilot — Streamlit entry point and multipage navigation.

Run with ``streamlit run app.py`` (Home.py is an alias entrypoint). The
themed look (sky, clouds, plane) is applied once here so every page shares
it; the navigation is built from :func:`careerpilot.navigation.build_pages`
— the same registry the Home landing resolves its buttons from.
"""

from __future__ import annotations

import streamlit as st

from careerpilot import state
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


def main() -> None:
    """Build the multipage app and run the selected page."""
    nav = st.navigation(build_pages())
    nav.run()
    _render_sidebar_status()


if __name__ == "__main__":
    main()
