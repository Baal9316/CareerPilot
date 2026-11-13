"""Tests for resume storage — repository.create_resume / list_resumes."""

import pytest

from careerpilot import repository
from careerpilot.db import get_connection, init_db


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "test.db"
    init_db(path)
    connection = get_connection(path)
    yield connection
    connection.close()


def _profile(conn, name="Ada Lovelace"):
    return repository.create_profile(conn, name=name)


def test_create_and_list_resumes(conn):
    pid = _profile(conn)
    first = repository.create_resume(
        conn, profile_id=pid, filename="cv.pdf", file_type="pdf", raw_text="text A", parser="pymupdf"
    )
    second = repository.create_resume(
        conn, profile_id=pid, filename="cv.docx", file_type="docx", raw_text="text B", parser="python-docx"
    )
    rows = repository.list_resumes(conn, profile_id=pid)
    assert [row["id"] for row in rows] == [second, first]  # newest first
    assert rows[0]["filename"] == "cv.docx"
    assert rows[0]["raw_text"] == "text B"
    assert rows[1]["parser"] == "pymupdf"
    assert rows[1]["file_type"] == "pdf"


def test_create_resume_rejects_bad_file_type(conn):
    pid = _profile(conn)
    with pytest.raises(ValueError, match="file type"):
        repository.create_resume(
            conn, profile_id=pid, filename="cv.txt", file_type="txt", raw_text="x", parser="pymupdf"
        )


def test_resumes_are_isolated_per_profile(conn):
    p1 = _profile(conn, name="Ada")
    p2 = _profile(conn, name="Grace Hopper")
    repository.create_resume(
        conn, profile_id=p1, filename="a.pdf", file_type="pdf", raw_text="A", parser="pymupdf"
    )
    assert repository.list_resumes(conn, profile_id=p2) == []


def test_profile_delete_cascades_resumes(conn):
    pid = _profile(conn)
    repository.create_resume(
        conn, profile_id=pid, filename="a.pdf", file_type="pdf", raw_text="A", parser="pymupdf"
    )
    conn.execute("DELETE FROM profiles WHERE id = ?", (pid,))
    conn.commit()
    assert repository.list_resumes(conn, profile_id=pid) == []
