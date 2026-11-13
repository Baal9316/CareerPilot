"""Tests for careerpilot.parsing — local extraction, no network or keys."""

import io

import pymupdf
import pytest
from docx import Document

from careerpilot import parsing


def _pdf_bytes(lines: list[str]) -> bytes:
    """Build a one-page PDF whose text layer contains *lines*."""
    doc = pymupdf.open()
    try:
        page = doc.new_page()
        for offset, line in enumerate(lines, start=1):
            page.insert_text((72, 72 * offset), line)
        return doc.tobytes()
    finally:
        doc.close()


def _docx_bytes(lines: list[str]) -> bytes:
    """Build a .docx with *lines* as paragraphs plus one two-cell table row."""
    doc = Document()
    for line in lines:
        doc.add_paragraph(line)
    table = doc.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text = "Skill"
    table.rows[0].cells[1].text = "Python"
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def test_file_type_detection():
    assert parsing.file_type("resume.PDF") == "pdf"
    assert parsing.file_type("resume.docx") == "docx"
    assert parsing.file_type("resume.pdf") == "pdf"
    assert parsing.file_type("resume.txt") is None
    assert parsing.file_type("") is None


def test_extract_text_from_pdf():
    text = parsing.extract_text("resume.pdf", _pdf_bytes(["IT Resume", "Python Developer"]))
    assert "IT Resume" in text
    assert "Python Developer" in text


def test_extract_text_from_docx():
    text = parsing.extract_text("resume.docx", _docx_bytes(["IT Resume", "Python Developer"]))
    assert "IT Resume" in text
    assert "Python Developer" in text
    assert "Skill | Python" in text


def test_extract_text_rejects_unsupported_type():
    with pytest.raises(ValueError, match="Unsupported file type"):
        parsing.extract_text("resume.txt", b"hello")


def test_extract_text_uppercase_extension():
    text = parsing.extract_text("Curriculum Vitae.PDF", _pdf_bytes(["Hello Work"]))
    assert "Hello Work" in text
