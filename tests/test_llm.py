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
