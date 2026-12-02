"""Home page: the themed CareerPilot landing — welcome copy and quick links.

This is the default page of the app and doubles as the standalone welcome
screen reachable via ``streamlit run app.py`` or ``streamlit run Home.py``.
The sky/clouds/plane look comes from the shared ``theme`` module at the
repo root, applied once by ``app.py`` so every page shares it.
"""

from __future__ import annotations

import streamlit as st

from theme import SLATE, logo_svg

TITLE = "Home"
DESCRIPTION = "Your AI copilot for landing the job."
EMPTY_STATE = (
    "No career journey started yet — search jobs or prep your profile to take off."
)

# ---- EDIT THESE if page names ever change ---------------------------------
# st.switch_page / st.page_link need the real st.Page instances: a bare
# file name ("pages/Jobs.py") or a url string ("jobs") raises
# StreamlitPageNotFoundError. Targets are resolved by TITLE from
# careerpilot.navigation — a wrong name here makes the button error, as
# expected.
JOBS_PAGE = "Jobs"
PROFILE_PAGE = "Profile"
NETWORKING_PAGE = "Networking"
TODO_PAGE = None        # e.g. "To-do list" once such a page exists
RESOURCES_PAGE = None   # e.g. "Resources" once such a page exists
# --------------------------------------------------------------------------


def _resolve(title: str | None):
    """The registered Page instance for *title*, or None to hide the link."""
    if title is None:
        return None
    from careerpilot.navigation import page  # lazy: avoids import-time cycle

    return page(title)


def render() -> None:
    """Render the Home landing page."""
    st.markdown(
        f"""
        <div style="text-align:center; margin: 2.5rem 0 2.2rem;">
          {logo_svg(58)}
          <div class="cp-display" style="font-size:1.1rem; font-weight:600; margin-top:.4rem; color:{SLATE};">CareerPilot</div>
          <h1 style="font-size:3.4rem; line-height:1.08; margin:.9rem 0 .6rem;">Your AI copilot for<br>landing the job.</h1>
          <p style="font-size:1.2rem; color:{SLATE}; max-width:34rem; margin:0 auto;">
            Find roles that fit, tailor your materials, and keep every conversation on track.
          </p>
        </div>
        <style>
          .stButton > button {{ min-height: 5.2rem; font-size: 1.35rem; width: 100%; }}
          button[id^="topnav_"] {{ min-height: 2.4rem !important; font-size: .95rem !important; }}
          .cp-sub {{ text-align:center; color:{SLATE}; margin-top:.6rem; font-size:1rem; }}
        </style>
        """,
        unsafe_allow_html=True,
    )

    left, right = st.columns(2, gap="large")
    with left:
        if st.button(
            "Search for Jobs", type="primary", use_container_width=True, key="go_jobs"
        ):
            st.switch_page(_resolve(JOBS_PAGE))
        st.markdown(
            '<div class="cp-sub">Browse roles and see how well you match.</div>',
            unsafe_allow_html=True,
        )
    with right:
        if st.button(
            "Prep for Takeoff", type="secondary", use_container_width=True, key="go_profile"
        ):
            st.switch_page(_resolve(PROFILE_PAGE))
        st.markdown(
            '<div class="cp-sub">Upload your resume or LinkedIn to get started.</div>',
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:2.4rem'></div>", unsafe_allow_html=True)

    links = [
        ("Networking", _resolve(NETWORKING_PAGE)),
        ("To-do list", _resolve(TODO_PAGE)),
        ("Resources", _resolve(RESOURCES_PAGE)),
    ]
    links = [(label, target) for label, target in links if target]
    cols = st.columns(len(links))
    for col, (label, target) in zip(cols, links):
        with col:
            st.page_link(target, label=label, use_container_width=True)
