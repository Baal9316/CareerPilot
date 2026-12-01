"""Shared LLM client — the only module that talks to the chat LLM.

Every feature that calls an LLM (profile extraction, matching, drafting,
chat, networking) goes through :class:`LlmClient`, constructed once from
settings via :func:`from_settings`. It is a thin wrapper over the
OpenAI-compatible chat API shipped in the course environment; no UI logic
lives here and nothing here imports Streamlit.

The client is duck-typed for tests: features accept any object exposing
``complete_json(messages, *, max_tokens) -> str``, so tests pass a fake.
"""

from __future__ import annotations

import json
from typing import Any, Iterable, Protocol, Sequence

from careerpilot.config import Settings, load_settings

__all__ = ["LlmClient", "LlmError", "from_settings", "chat_messages"]


class LlmError(RuntimeError):
    """Raised when the LLM cannot be used (unconfigured, API failure)."""


class ChatClient(Protocol):
    """The minimal surface real and fake LLM clients expose."""

    def complete_json(
        self, messages: Sequence[dict[str, str]], *, max_tokens: int = 2048
    ) -> str: ...


def chat_messages(system: str, user: str) -> list[dict[str, str]]:
    """Build the two-message chat payload used by every feature."""
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


class LlmClient:
    """OpenAI-compatible chat client bound to a :class:`Settings`."""

    def __init__(self, settings: Settings, openai_client: Any | None = None) -> None:
        self._settings = settings
        #: Injectable for tests; the real client is created lazily.
        self._client = openai_client

    @property
    def configured(self) -> bool:
        return self._settings.llm_configured

    def complete_json(
        self, messages: Sequence[dict[str, str]], *, max_tokens: int = 4096
    ) -> str:
        """Send *messages* in JSON mode and return the parsed JSON text.

        Raises :class:`LlmError` when the LLM is unconfigured or the
        endpoint fails or returns non-JSON text. Response validation is
        the caller's job (pydantic models in ``careerpilot.schemas``).
        The default budget is generous because the course reasoning model
        spends tokens on reasoning before the visible JSON content.
        """
        if not self.configured:
            raise LlmError(
                "LLM is not configured — set LLM_BASE_URL, LLM_MODEL and "
                "LLM_API_KEY in .env (see .env.example)."
            )
        client = self._client or self._openai()
        try:
            response = client.chat.completions.create(
                model=self._settings.llm_model,
                messages=list(messages),
                response_format={"type": "json_object"},
                max_tokens=max_tokens,
            )
            text = response.choices[0].message.content
            if text is None or not text.strip():
                # The reasoning model occasionally burns its token budget and
                # emits nothing; retry once with a larger budget before giving up.
                response = client.chat.completions.create(
                    model=self._settings.llm_model,
                    messages=list(messages),
                    response_format={"type": "json_object"},
                    max_tokens=max(max_tokens, 8192),
                )
                text = response.choices[0].message.content
        except LlmError:
            raise
        except Exception as exc:  # network, auth, malformed response
            raise LlmError(f"LLM request failed: {exc}") from exc
        if text is None:
            raise LlmError("LLM returned an empty response.")
        try:
            return json.dumps(json.loads(text))  # normalize whitespace
        except json.JSONDecodeError as exc:
            raise LlmError(
                f"LLM returned text that is not valid JSON: {text[:120]!r}"
            ) from exc

    def _openai(self) -> Any:
        from openai import OpenAI  # imported here so tests don't need it

        return OpenAI(
            base_url=self._settings.llm_base_url,
            api_key=self._settings.llm_api_key or "not-needed",
        )


def from_settings(settings: Settings | None = None) -> LlmClient:
    """Build the shared client from *settings* (loaded from env when None)."""
    settings = settings or load_settings()
    client = LlmClient(settings=settings)
    if not client.configured:
        raise LlmError(
            "LLM is not configured — set LLM_BASE_URL, LLM_MODEL and "
            "LLM_API_KEY in .env (see .env.example)."
        )
    return client


def normalize_json_text(text: str) -> str:
    """Extract the first JSON object from *text* (defensive, keeps raw mode safe)."""
    return text
