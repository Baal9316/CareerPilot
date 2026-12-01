"""End-to-end Profile upload flow — AppTest against a tmp database, no network."""

import io
import sqlite3
from pathlib import Path

import pymupdf
from docx import Document
from streamlit.testing.v1 import AppTest

from careerpilot.db import get_connection, init_db, SCHEMA_VERSION

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = str(REPO_ROOT / "app.py")

#: Pre-v2 schema (T05 v1) — enough of the real v1 DDL for migration testing.
V1_DDL = """
CREATE TABLE profiles (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    name TEXT,
    email TEXT,
    desired_title TEXT,
    location TEXT,
    experience_level TEXT,
    work_arrangement TEXT CHECK (work_arrangement IN ('remote', 'hybrid', 'onsite', 'any')),
    updated_at TEXT
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY,
    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
    source TEXT NOT NULL CHECK (source IN ('adzuna', 'sample')),
    external_id TEXT NOT NULL,
    title TEXT NOT NULL,
    company TEXT,
    location TEXT,
    description TEXT,
    salary_min REAL,
    salary_max REAL,
    url TEXT,
    posted_at TEXT,
    fetched_at TEXT,
    UNIQUE (source, external_id)
);
"""


def _pdf_bytes(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    try:
        page = doc.new_page()
        for offset, line in enumerate(lines, start=1):
            page.insert_text((72, 72 * offset), line)
        return doc.tobytes()
    finally:
        doc.close()


def _docx_bytes(lines: list[str]) -> bytes:
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _row_counts(db_path):
    conn = get_connection(db_path)
    try:
        try:
            profiles = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
            resumes = conn.execute("SELECT COUNT(*) FROM resumes").fetchone()[0]
        except sqlite3.OperationalError:  # no tables yet (nothing was ever stored)
            profiles = resumes = 0
    finally:
        conn.close()
    return profiles, resumes


def _sidebar_text(at) -> str:
    return " ".join(getattr(element, "value", "") for element in at.sidebar)


def test_upload_stores_profile_and_updates_sidebar(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    assert not at.exception
    assert "No profile loaded" in _sidebar_text(at)

    at.file_uploader[0].set_value(
        ("resume.pdf", _pdf_bytes(["IT Resume", "Python Developer"]), "application/pdf")
    )
    at.run()
    assert not at.exception

    assert "Profile loaded (id 1)" in _sidebar_text(at)
    main_text = " ".join(str(getattr(element, "value", "")) for element in at.main)
    assert "Resume stored for profile #1." in main_text
    assert "IT Resume" in main_text
    assert _row_counts(tmp_path / "test.db") == (1, 1)

    # Another rerun with the same file must not duplicate profile/resume rows.
    at.run()
    assert not at.exception
    assert _row_counts(tmp_path / "test.db") == (1, 1)


def test_second_upload_updates_existing_profile(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    at.file_uploader[0].set_value(
        ("first.pdf", _pdf_bytes(["First Resume"]), "application/pdf")
    )
    at.run()
    assert not at.exception
    assert "Profile loaded (id 1)" in _sidebar_text(at)

    at.file_uploader[0].set_value(
        ("second.docx", _docx_bytes(["Second Resume"]), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    )
    at.run()
    assert not at.exception
    assert "Profile loaded (id 1)" in _sidebar_text(at)  # same profile, new upload
    assert _row_counts(tmp_path / "test.db") == (1, 2)


def test_seeded_profile_shows_loaded_state(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP)
    at.session_state["current_profile_id"] = 7
    at.run()
    assert not at.exception
    assert "Profile loaded (id 7)" in _sidebar_text(at)


def test_corrupt_pdf_shows_error_and_stores_nothing(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    at.file_uploader[0].set_value(("broken.pdf", b"%PDF-1.4 this is not a real pdf", "application/pdf"))
    at.run()
    assert not at.exception  # error surfaced via st.error, not an app crash
    main_text = " ".join(str(getattr(element, "value", "")) for element in at.main)
    assert "Could not process the resume" in main_text
    assert "no text extracted" in main_text.lower()
    assert _row_counts(tmp_path / "test.db") == (0, 0)


def test_docx_upload_stores_correct_fields(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    at.file_uploader[0].set_value(
        ("cv.docx", _docx_bytes(["Cover letter target", "Python API engineer"]),
         "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    )
    at.run()
    assert not at.exception
    assert "Profile loaded (id 1)" in _sidebar_text(at)
    conn = get_connection(tmp_path / "test.db")
    try:
        row = conn.execute("SELECT * FROM resumes WHERE id = 1").fetchone()
        profile_row = conn.execute("SELECT raw_resume_text FROM profiles WHERE id = 1").fetchone()
    finally:
        conn.close()
    assert row["file_type"] == "docx"
    assert row["parser"] == "python-docx"
    assert row["filename"] == "cv.docx"
    assert "Python API engineer" in row["raw_text"]
    assert "Python API engineer" in profile_row["raw_resume_text"]


def test_empty_text_pdf_warns_but_stores(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    blank = pymupdf.open()
    try:
        blank.new_page()  # no text layer, like a scanned PDF
        data = blank.tobytes()
    finally:
        blank.close()
    at.file_uploader[0].set_value(("scanned.pdf", data, "application/pdf"))
    at.run()
    assert not at.exception
    main_text = " ".join(str(getattr(element, "value", "")) for element in at.main)
    assert "Resume stored for profile #1." in main_text
    assert "No extractable text was found" in main_text
    assert _row_counts(tmp_path / "test.db") == (1, 1)


def test_long_resume_preview_shows_full_text(monkeypatch, tmp_path):
    """The extracted text is shown in full — no 2000-char cap."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile

    # A real multi-page PDF (3 pages x 30 lines) so every line is on paper.
    doc = pymupdf.open()
    try:
        for page_no in range(3):
            page = doc.new_page()
            for i in range(30):
                line = f"HEAD-line-{page_no * 30 + i:02d} " + "y" * 20
                page.insert_text((72, 60 + 22 * i), line)
        data = doc.tobytes()
    finally:
        doc.close()

    at.file_uploader[0].set_value(("long.pdf", data, "application/pdf"))
    at.run()
    assert not at.exception
    main_text = " ".join(str(getattr(element, "value", "")) for element in at.main)
    assert "HEAD-line-00" in main_text          # head of the text is shown
    assert "HEAD-line-89" in main_text          # last line: the full text is visible
    assert "(no text extracted)" not in main_text


def test_fresh_session_reopens_the_saved_profile(monkeypatch, tmp_path):
    """A new session (page refresh, app restart) reopens the latest saved
    profile, and uploading again adds a resume to it instead of creating a
    duplicate profile (previously every session made a new one)."""
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    pdf = _pdf_bytes(["Hello Work"])

    at1 = AppTest.from_file(APP).run()
    at1.button(key="go_profile").click().run()  # Home landing -> Profile
    at1.file_uploader[0].set_value(("resume.pdf", pdf, "application/pdf"))
    at1.run()
    assert "Profile loaded (id 1)" in _sidebar_text(at1)

    at2 = AppTest.from_file(APP).run()  # new session
    assert "Profile loaded (id 1)" in _sidebar_text(at2)  # restored, not lost
    at2.button(key="go_profile").click().run()
    at2.file_uploader[0].set_value(("resume.pdf", pdf, "application/pdf"))
    at2.run()
    assert not at2.exception
    assert "Profile loaded (id 1)" in _sidebar_text(at2)
    assert _row_counts(tmp_path / "test.db") == (1, 2)  # one profile, two uploads


def test_fresh_session_restores_the_latest_of_several_profiles(monkeypatch, tmp_path):
    db_path = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    from careerpilot import repository
    from careerpilot.db import init_db

    init_db(db_path)
    conn = get_connection(db_path)
    try:
        repository.create_profile(conn, raw_resume_text="older")
        newest = repository.create_profile(conn, raw_resume_text="newer")
    finally:
        conn.close()
    at = AppTest.from_file(APP).run()
    assert not at.exception
    assert f"Profile loaded (id {newest})" in _sidebar_text(at)


def test_empty_database_still_shows_no_profile(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
    assert not at.exception
    assert "No profile loaded" in _sidebar_text(at)


def test_stale_profile_id_without_tables_does_not_crash(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "empty-dir" / "test.db"))
    at = AppTest.from_file(APP)
    at.session_state["current_profile_id"] = 1
    at.run()
    assert not at.exception
    at.button(key="go_profile").click().run()  # stale id still boots to Profile
    main_text = " ".join(str(getattr(element, "value", "")) for element in at.main)
    assert "No resume uploaded yet" in main_text  # falls back to the empty state


def test_upload_upgrades_v1_database(monkeypatch, tmp_path):
    """A pre-v2 database is migrated by init_db before the upload is stored."""
    db_path = tmp_path / "old.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(V1_DDL)
    conn.execute("PRAGMA user_version = 1")
    conn.commit()
    conn.close()

    monkeypatch.setenv("DATABASE_PATH", str(db_path))
    at = AppTest.from_file(APP).run()
    at.button(key="go_profile").click().run()  # Home landing -> Profile
    at.file_uploader[0].set_value(("resume.pdf", _pdf_bytes(["Hello Work"]), "application/pdf"))
    at.run()
    assert not at.exception
    assert "Profile loaded (id 1)" in _sidebar_text(at)
    assert _row_counts(db_path) == (1, 1)

    conn = get_connection(db_path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        text = conn.execute("SELECT raw_resume_text FROM profiles WHERE id = 1").fetchone()[0]
    finally:
        conn.close()
    assert version == SCHEMA_VERSION
    assert "Hello Work" in text
