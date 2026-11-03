"""AppTest smoke tests for the Streamlit shell — no network, no keys."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

_REPO_ROOT = Path(__file__).resolve().parents[1]
APP_SCRIPT = str(_REPO_ROOT / "app.py")
PAGE_SCRIPTS = sorted(str(p) for p in (_REPO_ROOT / "pages").glob("*.py"))


@pytest.fixture
def isolated_env(monkeypatch, tmp_path):
    """Run from an empty directory so load_settings finds no .env file.

    The tests/ conftest already deletes every CareerPilot environment
    variable; pointing the cwd at an empty tmp dir keeps the developer's
    local .env out of the test run.
    """
    monkeypatch.chdir(tmp_path)


def test_app_runs_without_exceptions(isolated_env):
    at = AppTest.from_file(APP_SCRIPT).run()
    assert not at.exception
    sidebar_text = " ".join(getattr(element, "value", "") for element in at.sidebar)
    assert "Setup status" in sidebar_text
    # No keys configured, so every capability must show as unconfigured.
    assert sidebar_text.count("⚠️") >= 3


@pytest.mark.parametrize("script", PAGE_SCRIPTS, ids=[p.split("/")[-1][:-3] for p in PAGE_SCRIPTS])
def test_each_page_runs_without_exceptions(isolated_env, script):
    at = AppTest.from_file(script).run()
    assert not at.exception
