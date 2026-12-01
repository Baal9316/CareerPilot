"""Profile build feedback: progress steps and a button that can't be double-clicked.

Building a profile makes 2-3 slow LLM calls. Before this change the page
showed nothing while it worked, and a second click restarted the build.
"""

from __future__ import annotations

from streamlit.testing.v1 import AppTest

from careerpilot import state
from careerpilot.pages import profile as profile_page
from careerpilot.profiling import build_profile
from tests.test_profile_build_ui import APP, _upload_resume
from tests.test_profiling import GOOD_LINKEDIN, GOOD_PROFILE, GOOD_ROLES, LINKEDIN, RESUME, FakeLlm


def _record_steps(*responses, linkedin=None):
    steps = []
    build_profile(RESUME, FakeLlm(*responses), linkedin_text=linkedin, on_step=lambda label, done: steps.append((label, done)))
    return steps


def test_build_reports_each_step_in_order():
    steps = _record_steps(GOOD_PROFILE, GOOD_LINKEDIN, GOOD_ROLES, linkedin=LINKEDIN)
    assert [label for label, _ in steps] == [
        "Reading your resume", "Reading your LinkedIn profile", "Inferring target roles", "Done",
    ]
    fractions = [done for _, done in steps]
    assert fractions == sorted(fractions) and fractions[-1] == 1.0


def test_build_without_linkedin_skips_that_step():
    steps = _record_steps(GOOD_PROFILE, GOOD_ROLES)
    assert [label for label, _ in steps] == ["Reading your resume", "Inferring target roles", "Done"]


def test_on_step_is_optional():
    assert build_profile(RESUME, FakeLlm(GOOD_PROFILE, GOOD_ROLES)).target_roles


def _profile_page(monkeypatch, tmp_path, fake):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(profile_page, "from_settings", lambda: fake)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.button(key="go_profile").click().run()
    _upload_resume(at)
    assert not at.exception
    return at


def _build_button(at):
    return at.button(key="build_profile_btn")


def test_click_builds_once_and_re_enables_the_button(monkeypatch, tmp_path):
    fake = FakeLlm(GOOD_PROFILE, GOOD_LINKEDIN, GOOD_ROLES)
    at = _profile_page(monkeypatch, tmp_path, fake)
    at.text_area[0].set_value(LINKEDIN)
    at.run()
    assert _build_button(at).disabled is False

    _build_button(at).click().run()
    assert not at.exception, at.exception
    assert len(fake.calls) == 3  # resume, LinkedIn, roles — one build, not two
    assert _build_button(at).disabled is False  # usable again once the build is done
    assert not [b for b in at.button if b.key == "build_profile_btn_busy"]
    assert state.PROFILE_BUILD_KEY not in at.session_state  # request cleared
    assert not at.get("progress")  # bar removed once finished
    text = " ".join(str(getattr(e, "value", "")) for e in at.main)
    assert "Your AI profile is ready" in text


def test_failed_build_shows_error_and_re_enables_the_button(monkeypatch, tmp_path):
    fake = FakeLlm()  # no canned answers: every LLM call fails
    at = _profile_page(monkeypatch, tmp_path, fake)
    _build_button(at).click().run()
    assert not at.exception
    assert at.error  # readable error shown
    assert _build_button(at).disabled is False
    assert state.PROFILE_BUILD_KEY not in at.session_state
    assert not at.get("progress")  # no half-full bar left behind


def test_pending_request_runs_the_build_exactly_once(monkeypatch, tmp_path):
    """A rerun while the request is pending (what a second click used to cause)
    runs one build, then clears the request so it never repeats."""
    fake = FakeLlm(GOOD_PROFILE, GOOD_ROLES)
    at = _profile_page(monkeypatch, tmp_path, fake)
    at.session_state[state.PROFILE_BUILD_KEY] = True
    at.run()
    assert len(fake.calls) == 2
    at.run()
    assert len(fake.calls) == 2  # not rebuilt on the next rerun
