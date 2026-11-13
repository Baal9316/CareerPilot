"""End-to-end Profile upload flow — AppTest against a tmp database, no network."""

import io
from pathlib import Path

import pymupdf
from docx import Document
from streamlit.testing.v1 import AppTest

from careerpilot.db import get_connection

REPO_ROOT = Path(__file__).resolve().parents[1]
APP = str(REPO_ROOT / "app.py")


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
        profiles = conn.execute("SELECT COUNT(*) FROM profiles").fetchone()[0]
        resumes = conn.execute("SELECT COUNT(*) FROM resumes").fetchone()[0]
    finally:
        conn.close()
    return profiles, resumes


def _sidebar_text(at) -> str:
    return " ".join(getattr(element, "value", "") for element in at.sidebar)


def test_upload_stores_profile_and_updates_sidebar(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    at = AppTest.from_file(APP).run()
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
