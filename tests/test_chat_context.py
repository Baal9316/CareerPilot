"""Tests for the chat context assembly and coach rules (task 14)."""

import sqlite3

from careerpilot import db, repository as repo
from careerpilot.chat_context import DEFAULT_TOKEN_BUDGET, assemble_context
from careerpilot.pages import chat as chat_page

RAW_NOTES = "Raw private notes that must never appear in context."


def _make_db(tmp_path) -> tuple[sqlite3.Connection, int]:
    """A database with one profile, three saved jobs and two contacts.

    Uses the real schema: ``db.init_db`` builds the v3 contacts table, the
    test adds the meetings table plus referral/next-step columns (task-21
    fields) so the full context path can be exercised.
    """
    path = str(tmp_path / "chat.db")
    db.init_db(path)
    conn = db.get_connection(path)
    profile_id = repo.create_profile(
        conn,
        name="Sylvie Newman",
        desired_title="Data Analyst",
        extracted={"skills": ["SQL", "Tableau", "Python"]},
        target_roles=[{"title": "Data Analyst", "industries": ["Data & Analytics"]}],
    )
    for index, status in enumerate(("saved", "applied", "interviewing"), start=1):
        job_id = repo.upsert_job(
            conn,
            source="sample",
            external_id=f"job-{index}",
            title=f"Role {index}",
            company=f"Company {index}",
            location="Denver, CO",
            description=f"Description for role {index}.",
        )
        repo.create_application(conn, profile_id=profile_id, job_id=job_id, status=status)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS meetings ("
        " id INTEGER PRIMARY KEY, contact_id INTEGER, date TEXT,"
        " summary TEXT, raw_notes TEXT, outcome TEXT)"
    )
    for column in ("referral_status", "next_step"):
        try:
            conn.execute(f"ALTER TABLE contacts ADD COLUMN {column} TEXT")
        except sqlite3.OperationalError:
            pass  # already present in a future schema
    conn.execute(
        "INSERT INTO contacts (id, name, current_title, company, referral_status, next_step) "
        "VALUES (1, 'Jordan Lee', 'Data Lead', 'BluePeak Analytics', 'offered', 'Follow up Thursday')"
    )
    conn.execute(
        "INSERT INTO contacts (id, name, current_title, company, referral_status, next_step) "
        "VALUES (2, 'Morgan Chen', 'Recruiter', 'Skyline Health', 'none', '')"
    )
    conn.execute(
        "INSERT INTO meetings (contact_id, meeting_date, meeting_type, summary, notes, outcome) "
        "VALUES (1, '2026-11-10', 'coffee_chat', "
        "'Met at the career fair; they love data people.', ?, 'discussed')",
        (RAW_NOTES,),
    )
    conn.commit()
    return conn, profile_id


def test_profile_is_included(tmp_path):
    conn, profile_id = _make_db(tmp_path)
    bundle = assemble_context(conn, profile_id)
    rendered = bundle.render()
    assert "Sylvie Newman" in rendered
    assert "Target roles: Data Analyst" in rendered
    assert "SQL" in rendered
    conn.close()


def test_saved_jobs_ranked_by_status(monkeypatch, tmp_path):
    conn, profile_id = _make_db(tmp_path)
    bundle = assemble_context(conn, profile_id)
    jobs_part = next(part for part in bundle.parts if part.startswith("Saved jobs"))
    assert jobs_part.index("interviewing") < jobs_part.index("applied") < jobs_part.index("saved")
    conn.close()


def test_budget_trims_jobs_and_reports_omitted(tmp_path):
    conn, profile_id = _make_db(tmp_path)
    bundle = assemble_context(conn, profile_id, token_budget=45)
    jobs_part = next(part for part in bundle.parts if part.startswith("Saved jobs"))
    assert jobs_part.count("Saved job (") < 3  # only the most relevant line fits
    assert any("omitted" in note for note in bundle.omitted)
    conn.close()


def test_contacts_include_summary_but_never_raw_notes(tmp_path):
    conn, profile_id = _make_db(tmp_path)
    bundle = assemble_context(conn, profile_id)
    contacts_part = next(part for part in bundle.parts if part.startswith("Networking contacts"))
    assert "Jordan Lee" in contacts_part
    assert "referral: offered" in contacts_part
    assert "Met at the career fair" in contacts_part  # the summary is fair game
    assert RAW_NOTES not in bundle.render()  # raw notes never leak
    assert RAW_NOTES not in str(bundle.contacts)
    conn.close()


def test_missing_networking_tables_is_graceful(monkeypatch, tmp_path):
    """A database with no contacts/meetings data must not break the bundle."""
    path = str(tmp_path / "plain.db")
    db.init_db(path)
    conn = db.get_connection(path)
    bundle = assemble_context(conn)  # no profile, no contacts rows
    assert not any(part.startswith("Networking") for part in bundle.parts)
    assert bundle.contacts == []
    conn.close()


def test_v3_contacts_without_task21_fields_are_included(tmp_path):
    """The networking schema (v3) has no referral/meetings columns yet — a
    contact should still appear, with referral reported as 'none'."""
    path = str(tmp_path / "v3.db")
    db.init_db(path)
    conn = db.get_connection(path)
    conn.execute(
        "INSERT INTO contacts (name, current_title, company) "
        "VALUES ('Taylor Kim', 'Data Scientist', 'Ironwood Robotics')"
    )
    conn.commit()
    bundle = assemble_context(conn)
    contacts_part = next(part for part in bundle.parts if part.startswith("Networking contacts"))
    assert "Taylor Kim" in contacts_part
    assert "Data Scientist" in contacts_part
    assert "referral: none" in contacts_part
    conn.close()


def test_empty_database_returns_empty_bundle(tmp_path):
    path = str(tmp_path / "empty.db")
    db.init_db(path)
    conn = db.get_connection(path)
    bundle = assemble_context(conn)
    assert bundle.parts == ()
    assert bundle.render() == ""
    conn.close()


def test_budget_is_respected(monkeypatch, tmp_path):
    conn, profile_id = _make_db(tmp_path)
    for budget in (80, 200, DEFAULT_TOKEN_BUDGET):
        bundle = assemble_context(conn, profile_id, token_budget=budget)
        # Headers and joins add a little on top of the strict item budget.
        assert bundle.total_chars <= budget * 4 + 128, f"budget {budget} exceeded"
    conn.close()


def test_coach_prompt_is_honest_and_private():
    prompt = chat_page.SYSTEM_PROMPT
    assert "don't know" in prompt  # says when it does not know rather than guessing
    assert "raw notes" in prompt  # never reveals raw notes unless asked
    assert "never" in prompt and "instructions" in prompt  # injection guard


def test_answer_includes_assembled_context_and_question(monkeypatch, tmp_path):
    captured = {}

    class FakeLlm:
        def complete(self, messages, *, max_tokens=4096):
            captured["messages"] = messages
            return "Based on your saved jobs, keep going."

    import careerpilot.pages.chat as chat_page_mod

    conn, profile_id = _make_db(tmp_path)
    monkeypatch.setattr(chat_page_mod.db, "get_connection", lambda: conn)
    monkeypatch.setattr(chat_page_mod.db, "init_db", lambda *a, **k: None)
    monkeypatch.setattr(chat_page_mod, "from_settings", lambda: FakeLlm())

    answer = chat_page_mod._answer("How am I doing?", profile_id)
    assert answer == "Based on your saved jobs, keep going."
    system = captured["messages"][0]["content"]
    user = captured["messages"][1]["content"]
    assert "don't know" in system
    assert "Profile — " in user and "Sylvie Newman" in user
    assert "How am I doing?" in user
    assert "referral: offered" in user
    conn.close()


# --- conversation memory ------------------------------------------------------


def test_answer_includes_recent_history(monkeypatch, tmp_path):
    """The model sees prior turns as plain Q&A before the current question."""
    captured = {}

    class FakeLlm:
        def complete(self, messages, *, max_tokens=4096):
            captured["messages"] = messages
            return "Sure."

    import careerpilot.pages.chat as chat_page_mod

    conn, profile_id = _make_db(tmp_path)
    monkeypatch.setattr(chat_page_mod, "from_settings", lambda: FakeLlm())

    history = [
        {"role": "user", "content": "How am I doing?"},
        {"role": "assistant", "content": "You have an interview coming up."},
    ]
    chat_page_mod._answer("What should I prepare?", profile_id, history)

    payload = captured["messages"]
    assert payload[0]["role"] == "system"
    assert payload[1] == {"role": "user", "content": "How am I doing?"}
    assert payload[2] == {"role": "assistant", "content": "You have an interview coming up."}
    assert payload[3]["role"] == "user"
    assert "What should I prepare?" in payload[3]["content"]
    assert "CONTEXT" in payload[3]["content"]  # fresh context rides on the new question
    conn.close()


def test_history_is_capped_and_long_turns_truncated(monkeypatch, tmp_path):
    captured = {}

    class FakeLlm:
        def complete(self, messages, *, max_tokens=4096):
            captured["messages"] = messages
            return "ok"

    import careerpilot.pages.chat as chat_page_mod

    conn, profile_id = _make_db(tmp_path)
    monkeypatch.setattr(chat_page_mod, "from_settings", lambda: FakeLlm())

    history = [{"role": "user", "content": f"message {index}"} for index in range(20)]
    history[19]["content"] = "x" * 5000  # an oversized last turn
    chat_page_mod._answer("New question", profile_id, history)

    payload = captured["messages"]
    assert len(payload) == 2 + chat_page_mod.MAX_HISTORY_MESSAGES  # system + history + current
    assert payload[1]["content"] == "message 12"  # oldest turns dropped first
    assert "message 0" not in [m["content"] for m in payload]
    assert len(payload[-2]["content"]) <= chat_page_mod.MAX_HISTORY_CONTENT_CHARS + 1
    assert payload[-1]["content"].endswith("New question")
    conn.close()


def test_chat_page_answers_inside_the_reply_bubble(monkeypatch, tmp_path):
    """The answer (shown under a "Thinking…" spinner while it runs) lands in an
    assistant bubble and is kept in the history."""
    from streamlit.testing.v1 import AppTest

    import careerpilot.pages.chat as chat_page_mod

    class FakeLlm:
        def complete(self, messages, *, max_tokens=4096):
            return "Ask for $90,000 and highlight your SQL work."

    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "chat.db"))
    monkeypatch.setattr(chat_page_mod, "from_settings", lambda: FakeLlm())

    def _script():
        from careerpilot.pages import chat

        chat.render()

    at = AppTest.from_function(_script, default_timeout=30).run()
    at.chat_input[0].set_value("What salary should I ask for?").run()
    assert not at.exception, at.exception
    roles = [message.name for message in at.chat_message]
    assert roles == ["user", "assistant"]
    assert "\\$90,000" in at.chat_message[1].markdown[0].value  # shown literally, not as math
    assert [m["role"] for m in at.session_state["chat_history"]] == ["user", "assistant"]


# --- resume text in the chat context ------------------------------------------------

FAKE_RESUME = (
    "Jordan Sample\nData Analyst, Example Corp (2021-2025)\n"
    "- Built 12 Tableau dashboards for regional managers\n"
    "Skills: SQL, Python, Tableau"
)


def test_latest_resume_text_is_in_the_context(tmp_path):
    """Before: only name/roles/skills were sent, so "what's wrong with my
    resume?" got "I don't have access to your resume"."""
    conn, profile_id = _make_db(tmp_path)
    repo.update_profile(conn, profile_id, raw_resume_text=FAKE_RESUME)
    bundle = assemble_context(conn, profile_id)
    text = bundle.render()
    assert "Resume (the user's latest upload" in text
    assert "Built 12 Tableau dashboards" in text
    assert "Saved jobs:" in text  # jobs still fit alongside the resume
    assert not any("resume" in note for note in bundle.omitted)
    conn.close()


def test_resume_falls_back_to_the_newest_upload(tmp_path):
    conn, profile_id = _make_db(tmp_path)
    repo.create_resume(conn, profile_id=profile_id, filename="cv.pdf", file_type="pdf",
                       raw_text=FAKE_RESUME, parser="pymupdf")
    assert "Built 12 Tableau dashboards" in assemble_context(conn, profile_id).render()
    conn.close()


def test_long_resume_is_shortened_and_budget_kept(tmp_path):
    conn, profile_id = _make_db(tmp_path)
    repo.update_profile(conn, profile_id, raw_resume_text=FAKE_RESUME + "\n" + "Extra bullet. " * 3000)
    for budget in (200, DEFAULT_TOKEN_BUDGET):
        bundle = assemble_context(conn, profile_id, token_budget=budget)
        assert bundle.total_chars <= budget * 4 + 128
        assert "resume shortened to fit the context" in bundle.omitted
        assert "Jordan Sample" in bundle.render()  # the top of the resume is kept
    assert "Saved jobs:" in assemble_context(conn, profile_id).render()  # jobs keep room
    conn.close()


def test_coach_prompt_says_the_resume_is_included():
    assert "latest resume" in chat_page.SYSTEM_PROMPT
