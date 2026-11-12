"""Smoke tests: every Streamlit page imports without errors."""

import importlib

import pytest

PAGE_NAMES = (
    "home",
    "resume_improvement",
    "cover_letters",
    "matched_jobs",
    "application_tracker",
    "career_chat",
    "networking",
)


@pytest.mark.parametrize("page_name", PAGE_NAMES)
def test_page_imports_and_exposes_render(page_name):
    """Importing a page module must never raise; each page can be rendered."""
    module = importlib.import_module(f"careerpilot.pages.{page_name}")
    assert callable(getattr(module, "render"))


@pytest.mark.parametrize("page_name", PAGE_NAMES)
def test_page_placeholders_have_the_three_parts(page_name):
    """Every placeholder page has a heading, one-line description and empty state."""
    module = importlib.import_module(f"careerpilot.pages.{page_name}")
    assert isinstance(module.TITLE, str) and module.TITLE.strip()
    assert isinstance(module.DESCRIPTION, str) and module.DESCRIPTION.strip()
    assert isinstance(module.EMPTY_STATE, str) and module.EMPTY_STATE.strip()


def test_shared_state_lives_in_one_helper_module():
    """The session keys come only from careerpilot.state."""
    from careerpilot import state

    assert state.CURRENT_PROFILE_ID_KEY == "current_profile_id"
    assert state.SELECTED_JOB_KEY == "selected_job"
