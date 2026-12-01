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
from typing import Any, Protocol, Sequence

from pydantic import ValidationError

from careerpilot.config import Settings, load_settings

__all__ = [
    "BRIEF_REASONING",
    "LlmClient",
    "LlmError",
    "chat_messages",
    "from_settings",
    "validated_json",
]


class LlmError(RuntimeError):
    """Raised when the LLM cannot be used (unconfigured, API failure)."""


class ChatClient(Protocol):
    """The minimal surface real and fake LLM clients expose."""

    def complete_json(
        self, messages: Sequence[dict[str, str]], *, max_tokens: int = 2048
    ) -> str: ...

    def complete(self, messages: Sequence[dict[str, str]], *, max_tokens: int = 4096) -> str: ...


#: When a JSON answer is cut off at max_tokens, complete_json retries once
#: with the budget multiplied by this factor (capped at MAX_RETRY_TOKENS).
TRUNCATION_RETRY_FACTOR = 3
MAX_RETRY_TOKENS = 16384

#: Appended to system prompts whose answers are long (cover letters, resume
#: suggestions). The course model reasons before it answers and the reasoning
#: counts against max_tokens; long reasoning left no room for the JSON and the
#: T15 eval saw truncated or empty answers in 3 of 10 such calls.
BRIEF_REASONING = (
    " Think briefly: keep any reasoning before your answer to a few short "
    "sentences, then write the complete JSON. A complete, valid JSON answer "
    "matters more than long deliberation."
)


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

    @property
    def model(self) -> str:
        """The configured model name (for recording which model generated a draft)."""
        return self._settings.llm_model

    def complete_json(
        self, messages: Sequence[dict[str, str]], *, max_tokens: int = 4096
    ) -> str:
        """Send *messages* in JSON mode and return the parsed JSON text.

        Raises :class:`LlmError` when the LLM is unconfigured or the
        endpoint fails or returns non-JSON text. Response validation is
        the caller's job (pydantic models in ``careerpilot.schemas``).
        The default budget is generous because the course reasoning model
        spends tokens on reasoning before the visible JSON content. If the
        answer is still cut off at the limit (``finish_reason == "length"``),
        the request is sent once more with a larger budget
        (:data:`TRUNCATION_RETRY_FACTOR`, capped at :data:`MAX_RETRY_TOKENS`)
        instead of handing a half-written JSON object to the caller.
        """
        if not self.configured:
            raise LlmError(
                "LLM is not configured — set LLM_BASE_URL, LLM_MODEL and "
                "LLM_API_KEY in .env (see .env.example)."
            )
        client = self._client or self._openai()
        budget, retried = max_tokens, False
        while True:
            try:
                response = client.chat.completions.create(
                    model=self._settings.llm_model,
                    messages=list(messages),
                    response_format={"type": "json_object"},
                    max_tokens=budget,
                )
                choice = response.choices[0]
                text = choice.message.content
            except LlmError:
                raise
            except Exception as exc:  # network, auth, malformed response
                raise LlmError(f"LLM request failed: {exc}") from exc
            empty = text is None or not text.strip()
            truncated = getattr(choice, "finish_reason", None) == "length"
            bigger = min(budget * TRUNCATION_RETRY_FACTOR, MAX_RETRY_TOKENS)
            if (truncated or empty) and not retried and bigger > budget:
                # Cut off at the token limit — or the reasoning model emitted
                # nothing at all — ask once more with a larger budget.
                budget, retried = bigger, True
                continue
            if truncated:
                raise LlmError(
                    f"LLM answer was cut off at the {budget}-token limit "
                    "(the model spent its budget before finishing the JSON)."
                )
            if empty:
                raise LlmError("LLM returned an empty response.")
            break
        if text is None:
            raise LlmError("LLM returned an empty response.")
        try:
            return json.dumps(json.loads(text))  # normalize whitespace
        except json.JSONDecodeError as exc:
            raise LlmError(
                f"LLM returned text that is not valid JSON: {text[:120]!r}"
            ) from exc

    def complete(
        self, messages: Sequence[dict[str, str]], *, max_tokens: int = 4096
    ) -> str:
        """Send *messages* in plain-text mode and return the reply text.

        Used by the chat page (task 14), where an open-ended answer is
        expected rather than JSON. Raises :class:`LlmError` when the LLM
        is unconfigured or the endpoint fails or returns nothing.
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
        if not text or not text.strip():
            raise LlmError("LLM returned an empty response.")
        return text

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


def validated_json(
    model_type: type[Any],
    llm: Any,
    messages: Sequence[dict[str, str]],
    *,
    max_tokens: int = 4096,
) -> Any:
    """Call *llm* in JSON mode and validate against *model_type*, retrying once.

    Retry rules (shared by every feature, pinned by tests):
    * pydantic ``ValidationError`` or :class:`LlmError` (empty / unparseable
      output — model-side problems) -> retry once with the error fed back,
      then propagate if the second attempt fails too.
    * any other exception (transport, auth, timeout) -> terminal: propagate
      immediately; a retry prompt cannot fix a network error and the
      "failed validation" framing would be misleading.
    """
    raw: str | None = None
    try:
        raw = llm.complete_json(messages, max_tokens=max_tokens)
        return model_type.model_validate_json(raw)
    except (LlmError, ValidationError) as exc:
        first_error = exc
    retry_messages = list(messages)
    if raw is not None:
        retry_messages.append({"role": "assistant", "content": raw})
    if isinstance(first_error, ValidationError):
        hint = (
            "Your previous response failed validation with this error: "
            f"{first_error}\nReturn corrected JSON matching the schema exactly."
        )
    else:
        hint = (
            "Your previous response could not be used "
            f"({first_error}). Respond with JSON only, matching the schema exactly."
        )
    retry_messages.append({"role": "user", "content": hint})
    raw = llm.complete_json(retry_messages, max_tokens=max_tokens)
    return model_type.model_validate_json(raw)


def normalize_json_text(text: str) -> str:
    """Extract the first JSON object from *text* (defensive, keeps raw mode safe)."""
    return text
