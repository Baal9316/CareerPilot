"""Application settings loaded from environment variables and an optional .env file."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, fields

from dotenv import dotenv_values

__all__ = ["Settings", "load_settings"]

# Port reserved exclusively for Hermes; the app must never use it.
FORBIDDEN_PORT = 9000

# Field names whose values are secrets and must never appear in logs or repr.
_SECRET_FIELDS = frozenset({
    "llm_api_key",
    "ocr_api_key",
    "embed_api_key",
    "rerank_api_key",
    "adzuna_app_key",
    "adzuna_app_id",
})

_BASE_URL_FIELDS = ("llm_base_url", "ocr_base_url", "embed_base_url", "rerank_base_url")

_FORBIDDEN_PORT_RE = re.compile(rf":{FORBIDDEN_PORT}(?:/|$)")


@dataclass(frozen=True)
class Settings:
    """Runtime configuration for CareerPilot.

    Every value comes from the environment (optionally seeded by a ``.env``
    file). API keys are masked in ``__repr__`` and must never be logged.
    """

    llm_base_url: str = ""
    llm_model: str = ""
    llm_api_key: str = ""
    ocr_base_url: str = ""
    ocr_model: str = ""
    ocr_api_key: str = ""
    embed_base_url: str = ""
    embed_model: str = ""
    embed_api_key: str = ""
    rerank_base_url: str = ""
    rerank_model: str = ""
    rerank_api_key: str = ""
    adzuna_app_id: str = ""
    adzuna_app_key: str = ""
    adzuna_country: str = "us"
    database_path: str = "data/careerpilot.db"

    def __post_init__(self) -> None:
        """Reject any base URL that uses the Hermes-reserved port 9000."""
        for name in _BASE_URL_FIELDS:
            if _FORBIDDEN_PORT_RE.search(getattr(self, name)):
                raise ValueError(
                    f"{name} uses port {FORBIDDEN_PORT}, which is reserved for "
                    "Hermes; the app must only call ports 9001-9005."
                )

    def __repr__(self) -> str:
        """Dataclass repr with every secret value masked."""
        parts = []
        for field in fields(self):
            value = getattr(self, field.name)
            if field.name in _SECRET_FIELDS:
                value = "<unset>" if not value else "***"
            parts.append(f"{field.name}={value!r}")
        return f"{type(self).__name__}({', '.join(parts)})"

    @property
    def llm_configured(self) -> bool:
        """True when both the LLM base URL and API key are set."""
        return bool(self.llm_base_url and self.llm_api_key)

    @property
    def ocr_configured(self) -> bool:
        """True when both the OCR base URL and API key are set."""
        return bool(self.ocr_base_url and self.ocr_api_key)

    @property
    def adzuna_configured(self) -> bool:
        """True when both the Adzuna app id and app key are set."""
        return bool(self.adzuna_app_id and self.adzuna_app_key)


def load_settings(env_file: str | None = ".env") -> Settings:
    """Load settings from ``env_file`` (if present) and the environment.

    Real environment variables always take precedence over values from the
    ``.env`` file. The file is read with ``dotenv_values``, so loading never
    mutates ``os.environ``. Pass ``env_file=None`` to skip the file entirely
    and read the environment only. A missing file is not an error.
    """
    file_values = dotenv_values(env_file) if env_file is not None else {}
    values = {**file_values, **os.environ}
    return Settings(
        llm_base_url=values.get("LLM_BASE_URL", ""),
        llm_model=values.get("LLM_MODEL", ""),
        llm_api_key=values.get("LLM_API_KEY", ""),
        ocr_base_url=values.get("OCR_BASE_URL", ""),
        ocr_model=values.get("OCR_MODEL", ""),
        ocr_api_key=values.get("OCR_API_KEY", ""),
        embed_base_url=values.get("EMBED_BASE_URL", ""),
        embed_model=values.get("EMBED_MODEL", ""),
        embed_api_key=values.get("EMBED_API_KEY", ""),
        rerank_base_url=values.get("RERANK_BASE_URL", ""),
        rerank_model=values.get("RERANK_MODEL", ""),
        rerank_api_key=values.get("RERANK_API_KEY", ""),
        adzuna_app_id=values.get("ADZUNA_APP_ID", ""),
        adzuna_app_key=values.get("ADZUNA_APP_KEY", ""),
        adzuna_country=values.get("ADZUNA_COUNTRY", "us"),
        database_path=values.get("DATABASE_PATH", "data/careerpilot.db"),
    )
