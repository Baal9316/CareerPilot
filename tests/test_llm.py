"""Shared LLM client tests — the interface is duck-typed so other modules
can fake it, but the real client's behavior (URL wiring, JSON mode, error
handling) is pinned here.
"""

import json

import pytest

from careerpilot.llm import LlmClient, LlmError, from_settings
from careerpilot.config import Settings


class _FakeTransport:
    """Minimal stand-in for openai.OpenAI: records the request, returns JSON."""

    def __init__(self, payload: dict):
        self.payload = payload
        self.last_request = None

    def chat(self, **kwargs):
        self.last_request = kwargs
        return _FakeChatResponse(self.payload)


class _FakeChatResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def json(self):
        return self._payload


def _client(payload: dict, settings: Settings) -> tuple[LlmClient, _FakeTransport]:
    transport = _FakeTransport(payload)
    client = LlmClient(openai_client=_LlmStub(transport), settings=settings)
    return client, transport


class _LlmStub:
    """Stands in for openai.OpenAI; exposes chat.completions.create(message)."""

    def __init__(self, transport: _FakeTransport):
        self.chat = _ChatNamespace(transport)


class _ChatNamespace:
    def __init__(self, transport: _FakeTransport):
        self.completions = _ChatCompletions(transport)


class _ChatCompletions:
    def __init__(self, transport: _FakeTransport):
        self._transport = transport

    def create(self, **kwargs):
        return _FakeCompletion(self._transport, kwargs)


class _FakeCompletion:
    def __init__(self, transport: _FakeTransport, kwargs: dict):
        self._transport = transport
        self._kwargs = kwargs

    @property
    def choices(self):
        return [_FakeChoice(self._transport, self._kwargs)]


class _FakeChoice:
    def __init__(self, transport: _FakeTransport, kwargs: dict):
        self._transport = transport
        self._kwargs = kwargs

    @property
    def message(self):
        return _FakeMessage(self._transport, self._kwargs)


class _FakeMessage:
    def __init__(self, transport: _FakeTransport, kwargs: dict):
        self._transport = transport
        self._kwargs = kwargs

    @property
    def content(self):
        self._transport.last_request = self._kwargs
        return self._transport.payload["text"]


def test_from_settings_requires_configuration():
    """from_settings raises a clear error when the LLM is not configured."""
    unset = Settings(llm_base_url="", llm_model="", llm_api_key="")
    with pytest.raises(LlmError, match="not configured"):
        from_settings(unset)


def test_client_uses_model_and_json_mode():
    """The create call carries the configured model and JSON response format."""
    settings = Settings(
        llm_base_url="http://dobolyi.com:9001/v1",
        llm_model="qwen-test",
        llm_api_key="secret-key",
    )
    transport = _FakeTransport({"text": '{"ok": true}'})
    client = LlmClient(openai_client=_LlmStub(transport), settings=settings)
    result = client.complete_json(
        [{"role": "user", "content": "extract"}], max_tokens=777
    )
    assert json.loads(result) == {"ok": True}
    call = transport.last_request
    assert call["model"] == "qwen-test"
    assert call["max_tokens"] == 777
    assert call["response_format"] == {"type": "json_object"}
    assert call["messages"] == [{"role": "user", "content": "extract"}]


def test_complete_json_surfaces_api_failures_as_llm_error():
    """A failing transport becomes LlmError with a readable message."""

    class BoomChat:
        def __init__(self):
            self.completions = type(
                "BoomCompletions", (), {"create": lambda self, **kw: (_ for _ in ()).throw(RuntimeError("boom"))}
            )()

    class Boom:
        def __init__(self):
            self.chat = BoomChat()

    settings = Settings(llm_base_url="http://x", llm_model="m", llm_api_key="k")
    client = LlmClient(openai_client=Boom(), settings=settings)
    with pytest.raises(LlmError, match="boom"):
        client.complete_json([{"role": "user", "content": "hi"}])


def test_complete_json_uses_generous_default_token_budget():
    """The course reasoning model spends tokens on thinking before the JSON,
    so the default budget must stay generous (regression: empty responses at
    2048)."""
    settings = Settings(llm_base_url="http://x", llm_model="m", llm_api_key="k")
    transport = _FakeTransport({"text": "{}"})
    client = LlmClient(openai_client=_LlmStub(transport), settings=settings)
    client.complete_json([{"role": "user", "content": "hi"}])
    assert transport.last_request is not None
    assert transport.last_request["max_tokens"] >= 4096


def test_complete_json_rejects_non_json_output():
    """Non-JSON completion text raises LlmError, not a bare json error."""
    settings = Settings(llm_base_url="http://x", llm_model="m", llm_api_key="k")
    transport = _FakeTransport({"text": "oops not json"})
    client = LlmClient(openai_client=_LlmStub(transport), settings=settings)
    with pytest.raises(LlmError, match="not valid JSON"):
        client.complete_json([{"role": "user", "content": "hi"}])


class _SeqMessage:
    """Returns the payload's text as completion content."""

    def __init__(self, payload):
        self._payload = payload

    @property
    def content(self):
        return self._payload["text"]


class _SeqChoice:
    def __init__(self, payload):
        self._payload = payload

    @property
    def message(self):
        return _SeqMessage(self._payload)


class _SeqCompletion:
    def __init__(self, payload):
        self._payload = payload

    @property
    def choices(self):
        return [_SeqChoice(self._payload)]


class _SeqCompletions:
    def __init__(self, owner):
        self._owner = owner

    def create(self, **kwargs):
        self._owner.calls.append(kwargs)
        return _SeqCompletion(self._owner.payloads.pop(0))


class _SeqNamespace:
    def __init__(self, owner):
        self.completions = _SeqCompletions(owner)


class _SequencedClient:
    """openai.OpenAI stand-in yielding one payload per create() call."""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []
        self.chat = _SeqNamespace(self)


def test_complete_json_retries_empty_content_with_larger_budget():
    """An empty first response (reasoning budget burned) triggers one retry
    with a larger budget instead of failing the call."""
    settings = Settings(llm_base_url="http://x", llm_model="m", llm_api_key="k")
    sequenced = _SequencedClient([{"text": None}, {"text": '{"ok": true}'}])
    client = LlmClient(openai_client=sequenced, settings=settings)
    result = client.complete_json([{"role": "user", "content": "extract"}], max_tokens=4096)
    assert json.loads(result) == {"ok": True}
    assert len(sequenced.calls) == 2
    assert sequenced.calls[-1]["max_tokens"] >= 8192
    assert sequenced.calls[-1]["response_format"] == {"type": "json_object"}


def test_complete_json_empty_twice_raises():
    """Two empty responses in a row still raise a clear LlmError."""
    settings = Settings(llm_base_url="http://x", llm_model="m", llm_api_key="k")
    sequenced = _SequencedClient([{"text": None}, {"text": None}])
    client = LlmClient(openai_client=sequenced, settings=settings)
    with pytest.raises(LlmError, match="empty response"):
        client.complete_json([{"role": "user", "content": "hi"}], max_tokens=4096)
    assert len(sequenced.calls) == 2


def test_complete_json_retries_blank_string_once():
    """Whitespace-only content counts as empty and is retried once."""
    settings = Settings(llm_base_url="http://x", llm_model="m", llm_api_key="k")
    sequenced = _SequencedClient([{"text": "   "}, {"text": "{}"}])
    client = LlmClient(openai_client=sequenced, settings=settings)
    assert client.complete_json([{"role": "user", "content": "hi"}]) == "{}"
    assert len(sequenced.calls) == 2

# --- validated_json retry semantics --------------------------------------------

from collections import deque

from pydantic import BaseModel, ValidationError

from careerpilot.llm import validated_json


class _EchoModel(BaseModel):
    ok: bool


class _SeqLlm:
    """Duck-typed llm returning/raising from a queue; records every call."""

    def __init__(self, *responses):
        self.responses = deque(responses)
        self.calls = []

    def complete_json(self, messages, *, max_tokens=4096):
        self.calls.append(list(messages))
        item = self.responses.popleft()
        if isinstance(item, Exception):
            raise item
        return item


def test_validated_json_retries_validation_error_with_feedback():
    llm = _SeqLlm("not json", '{"ok": true}')
    result = validated_json(_EchoModel, llm, [{"role": "user", "content": "x"}])
    assert result.ok is True
    assert len(llm.calls) == 2
    retry_content = " ".join(str(m.get("content", "")) for m in llm.calls[1])
    assert "failed validation" in retry_content  # wording pinned by matching tests


def test_validated_json_retries_llm_error_with_generic_message():
    """An LlmError (empty/unparseable output) gets one retry; the message
    must not claim 'failed validation' for a non-validation error."""
    llm = _SeqLlm(LlmError("empty response"), '{"ok": true}')
    result = validated_json(_EchoModel, llm, [{"role": "user", "content": "x"}])
    assert result.ok is True
    assert len(llm.calls) == 2
    retry_content = " ".join(str(m.get("content", "")) for m in llm.calls[1])
    assert "failed validation" not in retry_content


def test_validated_json_does_not_retry_transport_errors():
    """A transport error is terminal — no misleading retry prompt."""
    import httpx

    llm = _SeqLlm(httpx.TimeoutException("request timed out"))
    with pytest.raises(httpx.TimeoutException):
        validated_json(_EchoModel, llm, [{"role": "user", "content": "x"}])
    assert len(llm.calls) == 1


def test_validated_json_second_failure_propagates():
    llm = _SeqLlm("bad", "still bad")
    with pytest.raises(ValidationError):
        validated_json(_EchoModel, llm, [{"role": "user", "content": "x"}])
    assert len(llm.calls) == 2
