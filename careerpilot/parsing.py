"""Resume text extraction for PDF and DOCX uploads (local parsing).

Extraction is fully local (PyMuPDF for PDF, python-docx for DOCX). The class
OCR endpoint (dots.mocr @9005) is a future parser: when its request format is
confirmed it becomes the primary parser here, with these functions as the
documented fallback.
"""

from __future__ import annotations

import io

import pymupdf
from docx import Document

SUPPORTED_EXTENSIONS = (".pdf", ".docx")

_EXTENSIONS = ((".pdf", "pdf"), (".docx", "docx"))


def file_type(filename: str) -> str | None:
    """Return ``'pdf'`` or ``'docx'`` from a filename, or None when unsupported."""
    name = (filename or "").lower()
    for extension, kind in _EXTENSIONS:
        if name.endswith(extension):
            return kind
    return None


def extract_text(filename: str, data: bytes) -> str:
    """Extract plain text from a PDF or DOCX resume.

    Raises ``ValueError`` for any other file type.
    """
    kind = file_type(filename)
    if kind == "pdf":
        return extract_pdf(data)
    if kind == "docx":
        return extract_docx(data)
    raise ValueError("Unsupported file type — upload a .pdf or .docx resume.")


def extract_pdf(data: bytes) -> str:
    """Return the text layer of a PDF document, trimmed."""
    document = pymupdf.open(stream=data, filetype="pdf")
    try:
        return "\n".join(str(page.get_text()) for page in document).strip()
    finally:
        document.close()


def extract_docx(data: bytes) -> str:
    """Return paragraph and table text of a .docx document, trimmed."""
    document = Document(io.BytesIO(data))
    parts = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n".join(parts)
