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
    """Remove every CareerPilot variable from the environment before each test.

    Also neutralizes a real ``.env`` file (setup step 3 creates one): tests
    must be hermetic whether or not the developer has configured secrets —
    otherwise the "unconfigured LLM" tests call a live endpoint.
    """
    for name in _CARERPILOT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    # Neutralize ONLY the repo-default ".env" (setup step 3 creates one) —
    # tests that read their own explicit env file still work.
    import careerpilot.config as config_module

    _original_dotenv_values = config_module.dotenv_values

    def _no_repo_env(dotenv_path=None, *args, **kwargs):
        if dotenv_path is None or str(dotenv_path) == ".env":
            return {}
        return _original_dotenv_values(dotenv_path, *args, **kwargs)

    monkeypatch.setattr(config_module, "dotenv_values", _no_repo_env)
