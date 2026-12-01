"""Dollar amounts render literally on every page that shows data.

Streamlit turns text between two "$" into LaTeX math ("$80,000–$100,000"
became a math-font "80, 000–100,000"). Pages pass data through md_safe.
"""

from streamlit.testing.v1 import AppTest

from careerpilot import repository as repo
from careerpilot.db import get_connection, init_db

PAY = "$90,000–$110,000"


def _no_math(values):
    """Every '$' in the rendered markdown is escaped (so no math mode)."""
    return all("$" not in v.replace("\\$", "") for v in values)


def _tracker_script():
    from careerpilot.pages import tracker

    tracker.render()


def _chat_script():
    from careerpilot.pages import chat

    chat.render()


def test_tracker_heading_with_pay_in_title(monkeypatch, tmp_path):
    db_path = tmp_path / "t.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    init_db(db_path)
    conn = get_connection(db_path)
    profile_id = repo.create_profile(conn, raw_resume_text="fake")
    job_id = repo.upsert_job(conn, source="sample", external_id="d-1", title=f"Analyst ({PAY})", company="Example Corp")
    repo.create_application(conn, profile_id=profile_id, job_id=job_id)
    conn.close()

    at = AppTest.from_function(_tracker_script, default_timeout=30)
    at.session_state["current_profile_id"] = profile_id
    at.run()
    assert not at.exception
    headings = [m.value for m in at.markdown if "Analyst" in m.value]
    assert headings and _no_math(headings)
    assert "\\$90,000" in headings[0]


def test_chat_answer_with_two_amounts(monkeypatch, tmp_path):
    at = AppTest.from_function(_chat_script, default_timeout=30)
    at.session_state["chat_history"] = [
        {"role": "user", "content": "Is $85,000 fair?"},
        {"role": "assistant", "content": f"The posting lists {PAY}, so $85,000 is low."},
    ]
    at.run()
    assert not at.exception
    messages = [m.value for m in at.markdown if "000" in m.value]
    assert len(messages) == 2 and _no_math(messages)
