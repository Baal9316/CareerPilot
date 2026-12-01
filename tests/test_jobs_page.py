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


# --- original-posting link -----------------------------------------------------------


def test_sample_postings_have_no_real_link():
    """The fictional sample jobs use reserved .example domains that never open."""
    from careerpilot.jobdata import load_sample_jobs
    from careerpilot.pages import jobs

    samples = load_sample_jobs()
    assert samples and not any(jobs.has_real_posting_url(job) for job in samples)


def test_live_posting_link_is_kept():
    from careerpilot.pages import jobs

    live = {"source": "adzuna", "url": "https://www.adzuna.com/details/12345"}
    assert jobs.has_real_posting_url(live)
    assert not jobs.has_real_posting_url({"source": "adzuna", "url": None})
    assert not jobs.has_real_posting_url({"source": "adzuna", "url": "javascript:alert(1)"})
    assert not jobs.has_real_posting_url({"source": "adzuna", "url": "https://jobs.acme.example/1"})


def test_similar_jobs_search_url():
    from urllib.parse import parse_qs, urlparse

    from careerpilot.pages import jobs

    url = jobs.similar_jobs_search_url({"title": "Data Analyst", "location": "Denver, CO"})
    parsed = urlparse(url)
    assert url.startswith(jobs.SIMILAR_JOBS_BASE)
    assert parse_qs(parsed.query) == {"keywords": ["Data Analyst"], "location": ["Denver, CO"]}
    remote = parse_qs(urlparse(jobs.similar_jobs_search_url({"title": "UX Researcher", "location": "Remote"})).query)
    assert remote == {"keywords": ["UX Researcher"]}


def test_sample_card_explains_the_missing_listing(monkeypatch, tmp_path):
    from careerpilot.pages import jobs

    at = _run_jobs_page(monkeypatch, tmp_path)
    assert any(c.value == jobs.SAMPLE_LINK_NOTE for c in at.caption)


def test_pay_band_dollars_are_escaped(monkeypatch, tmp_path):
    """"$80,000–$100,000" must not render as LaTeX math in the card caption."""
    at = _run_jobs_page(monkeypatch, tmp_path)
    pay_captions = [c.value for c in at.caption if "000" in c.value and "Remote" in c.value or "Onsite" in c.value]
    assert pay_captions
    assert all("$" not in c.replace("\\$", "") for c in pay_captions)


def test_pay_slider_shows_dollars(monkeypatch, tmp_path):
    at = _run_jobs_page(monkeypatch, tmp_path)
    pay = next(s for s in at.slider if s.label == "Pay range (annual)")
    assert pay.proto.format == "$%,d"
