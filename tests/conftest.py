"""Autouse environment cleanup so tests are hermetic on any machine."""

import pytest

from careerpilot.db import get_connection, init_db


@pytest.fixture
def conn_factory(tmp_path_factory):
    """Build an open SQLite connection on a fresh tmp database per request."""

    def _factory():
        db_path = tmp_path_factory.mktemp("db") / "test.db"
        init_db(db_path)
        return get_connection(db_path)

    return _factory

_CARERPILOT_ENV_VARS = (
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_API_KEY",
    "OCR_BASE_URL",
    "OCR_MODEL",
    "OCR_API_KEY",
    "EMBED_BASE_URL",
    "EMBED_MODEL",
    "EMBED_API_KEY",
    "RERANK_BASE_URL",
    "RERANK_MODEL",
    "RERANK_API_KEY",
    "ADZUNA_APP_ID",
    "ADZUNA_APP_KEY",
    "ADZUNA_COUNTRY",
    "DATABASE_PATH",
)


@pytest.fixture(autouse=True)
def _clean_careerpilot_env(monkeypatch):
    """Remove every CareerPilot variable from the environment before each test."""
    for name in _CARERPILOT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def conn_factory(tmp_path):
    """Yield a factory for isolated, initialized databases (networking tests)."""
    created = []

    def factory():
        from careerpilot.db import get_connection, init_db

        path = str(tmp_path / f"db-{len(created)}.db")
        init_db(path)
        conn = get_connection(path)
        created.append(conn)
        return conn

    yield factory
    for conn in created:
        conn.close()
