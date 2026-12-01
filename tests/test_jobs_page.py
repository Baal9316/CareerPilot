"""Jobs page AppTest — first-visit results and the "Select this job" button."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

REPO_ROOT = Path(__file__).resolve().parents[1]

_SCRIPT = f"""
import sys
sys.path.insert(0, {str(REPO_ROOT)!r})
from careerpilot.pages import jobs
jobs.render()
"""


def _run_jobs_page(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_string(_SCRIPT, default_timeout=60)
    at.run()
    assert not at.exception
    return at


def test_first_visit_lists_sample_jobs_without_searching(monkeypatch, tmp_path):
    """Opening the page shows postings before the user clicks Search."""
    from careerpilot.pages import jobs

    at = _run_jobs_page(monkeypatch, tmp_path)
    assert any("match your filters" in s.value for s in at.subheader)
    assert jobs.EMPTY_STATE not in [i.value for i in at.info]


def test_select_this_job_sets_the_selected_job(monkeypatch, tmp_path):
    """Clicking "Select this job" stores the posting for the Matches page."""
    at = _run_jobs_page(monkeypatch, tmp_path)
    button = next(b for b in at.button if b.key and b.key.startswith("select_"))
    job_id = int(button.key.removeprefix("select_"))
    button.click().run()
    assert not at.exception
    selected = at.session_state["selected_job"]
    assert selected["id"] == job_id
    assert any("Selected:" in i.value for i in at.info)
