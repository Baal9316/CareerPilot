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


def _status_text(at):
    """Joined text of the main area — the profile status is the chip in the
    top bar now, not a sidebar block."""
    return " ".join(
        str(getattr(element, "value", "")) for element in at.main
    )


def test_app_boots_to_default_page_without_profile():
    at = _run_app()
    # The default page is the themed Home landing (no st.title — a headline).
    headlines = [str(el.value) for el in at.markdown]
    assert any("Your AI copilot" in headline for headline in headlines)
    assert any(str(b.label) == "Search for Jobs" for b in at.button)
    assert any(str(b.label) == "Prep for Takeoff" for b in at.button)
    # the chip only appears once a profile is loaded — no empty-state text
    assert "Profile loaded" not in _status_text(at)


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


def test_topbar_chip_marks_a_loaded_profile():
    at = _run_app(current_profile_id=7)
    text = _status_text(at)
    assert "Profile loaded" in text
    assert "7" in text
