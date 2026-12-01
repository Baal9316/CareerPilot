"""Boot smoke tests: the multipage app starts and the sidebar reflects profile state."""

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


def _sidebar_text(at):
    parts = []
    for element in at.sidebar:
        value = getattr(element, "value", "")
        if value:
            parts.append(str(value))
    return " ".join(parts)


def test_app_boots_to_default_page_without_profile():
    at = _run_app()
    # The default page is the themed Home landing (no st.title — a headline).
    headlines = [str(el.value) for el in at.markdown]
    assert any("Your AI copilot" in headline for headline in headlines)
    assert any(str(b.label) == "Search for Jobs" for b in at.button)
    assert any(str(b.label) == "Prep for Takeoff" for b in at.button)
    assert "No profile loaded" in _sidebar_text(at)


def test_landing_search_button_switches_to_jobs_page():
    at = _run_app()
    at.button(key="go_jobs").click().run()
    assert not at.exception, at.exception
    titles = [element.value for element in at.title]
    assert "Jobs" in titles  # the switch actually navigated


def test_sidebar_marks_a_loaded_profile():
    at = _run_app(current_profile_id=7)
    text = _sidebar_text(at)
    assert "Profile loaded" in text
    assert "7" in text
