"""Tests for careerpilot.config — no network, no .env file required."""

from dataclasses import FrozenInstanceError

import pytest

from careerpilot.config import Settings, load_settings


def test_loads_from_environment(monkeypatch):
    monkeypatch.delenv("DATABASE_PATH", raising=False)  # conftest defaults it to a tmp db
    monkeypatch.setenv("LLM_BASE_URL", "http://dobolyi.com:9001/v1")
    monkeypatch.setenv("LLM_MODEL", "cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit")
    monkeypatch.setenv("LLM_API_KEY", "test-key-123")
    settings = load_settings(env_file=None)
    assert settings.llm_base_url == "http://dobolyi.com:9001/v1"
    assert settings.llm_model == "cyankiwi/Qwen3.6-35B-A3B-AWQ-4bit"
    assert settings.llm_api_key == "test-key-123"
    # Non-secret defaults apply when the variable is absent.
    assert settings.adzuna_country == "us"
    assert settings.database_path == "data/careerpilot.db"


def test_port_9000_rejected(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://dobolyi.com:9000/v1")
    with pytest.raises(ValueError, match="9000"):
        load_settings(env_file=None)
    # ... for any of the four base URL fields.
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    monkeypatch.setenv("EMBED_BASE_URL", "http://dobolyi.com:9000")
    with pytest.raises(ValueError, match="9000"):
        load_settings(env_file=None)
    monkeypatch.delenv("EMBED_BASE_URL", raising=False)
    monkeypatch.setenv("RERANK_BASE_URL", "http://dobolyi.com:9000/")
    with pytest.raises(ValueError, match="9000"):
        load_settings(env_file=None)
    # Port 90000 must NOT be rejected (substring confusion guard).
    monkeypatch.delenv("RERANK_BASE_URL", raising=False)
    monkeypatch.setenv("OCR_BASE_URL", "http://dobolyi.com:90000/v1")
    settings = load_settings(env_file=None)
    assert settings.ocr_base_url == "http://dobolyi.com:90000/v1"


def test_repr_masks_secrets(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "super-secret-llm-value")
    monkeypatch.setenv("ADZUNA_APP_KEY", "another-secret-value")
    monkeypatch.setenv("ADZUNA_APP_ID", "secret-id-value")
    monkeypatch.setenv("LLM_BASE_URL", "http://dobolyi.com:9001/v1")
    rendered = repr(load_settings(env_file=None))
    assert "super-secret-llm-value" not in rendered
    assert "another-secret-value" not in rendered
    assert "secret-id-value" not in rendered
    assert "***" in rendered
    # Unset secrets render as <unset>.
    empty = load_settings(env_file=None)
    assert "<unset>" in repr(empty)


def test_configured_flags(monkeypatch):
    settings = load_settings(env_file=None)
    assert not settings.llm_configured
    assert not settings.ocr_configured
    assert not settings.adzuna_configured

    monkeypatch.setenv("LLM_BASE_URL", "http://dobolyi.com:9001/v1")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("OCR_BASE_URL", "http://dobolyi.com:9005/v1")
    monkeypatch.setenv("OCR_API_KEY", "k")
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "key")
    configured = load_settings(env_file=None)
    assert configured.llm_configured
    assert configured.ocr_configured
    assert configured.adzuna_configured


def test_env_file_does_not_override_real_env(monkeypatch, tmp_path):
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODEL=from-file\nLLM_BASE_URL=http://example.com:9999/v1\n")
    monkeypatch.setenv("LLM_MODEL", "from-real-env")
    settings = load_settings(env_file=str(env_file))
    assert settings.llm_model == "from-real-env"
    assert settings.llm_base_url == "http://example.com:9999/v1"


def test_missing_env_file_is_fine(tmp_path):
    settings = load_settings(env_file=str(tmp_path / "does-not-exist.env"))
    assert settings.llm_base_url == ""


def test_settings_are_frozen(monkeypatch):
    settings = load_settings(env_file=None)
    with pytest.raises(FrozenInstanceError):
        settings.llm_model = "other"
