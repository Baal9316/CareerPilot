"""Boot smoke tests: the multipage app starts and the top bar reflects profile state."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

pytest.importorskip("streamlit.testing.v1")

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"


def _run_app(**session_state):
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    for key, value in session_state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception
    return at


def _loaded_profile(at):
    """The profile id the session has loaded (None when none) — the top-bar
    "Profile loaded" chip was removed, so tests check the state directly."""
    return at.session_state["current_profile_id"] if "current_profile_id" in at.session_state else None



def test_app_boots_to_default_page_without_profile():
    at = _run_app()
    # The default page is the themed Home landing (no st.title — a headline).
    headlines = [str(el.value) for el in at.markdown]
    assert any("Your AI copilot" in headline for headline in headlines)
    assert any(str(b.label) == "Search for Jobs" for b in at.button)
    assert any(str(b.label) == "Prep for Takeoff" for b in at.button)
    assert _loaded_profile(at) is None


def test_landing_search_button_switches_to_jobs_page():
    at = _run_app()
    at.button(key="go_jobs").click().run()
    assert not at.exception, at.exception
    titles = [element.value for element in at.title]
    assert "Jobs" in titles  # the switch actually navigated


def test_topbar_navigation_buttons_switch_pages():
    at = _run_app()
    # the navy top bar has one pill per page (sidebar nav is hidden)
    labels = [str(b.label) for b in at.button]
    for expected in ("Home", "Profile", "Jobs", "Networking", "Chat"):
        assert expected in labels
    at.button(key="topnav_jobs").click().run()
    assert not at.exception, at.exception
    assert "Jobs" in [element.value for element in at.title]


def test_topbar_has_no_profile_id_chip():
    """The "Profile loaded (id N)" chip was removed from the top bar."""
    at = _run_app(current_profile_id=7)
    shown = " ".join(str(getattr(el, "value", "")) for el in at.main)
    assert "Profile loaded" not in shown
    assert "(id 7)" not in shown
