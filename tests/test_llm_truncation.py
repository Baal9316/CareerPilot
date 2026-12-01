"""complete_json retries once with a bigger budget when the answer is cut off.

The course reasoning model spends tokens thinking before it writes the JSON;
at the default 4096 the visible answer was sometimes cut off mid-object
(seen in the T15 eval and on the Profile page). The API reports this as
finish_reason == "length".
"""

from types import SimpleNamespace

import pytest

from careerpilot import llm as llm_module
from careerpilot.config import Settings
from careerpilot.llm import LlmClient, LlmError

SETTINGS = Settings(llm_base_url="http://example.test/v1", llm_model="fake-model", llm_api_key="k")


class ScriptedOpenAI:
    """Returns the scripted (content, finish_reason) answers in order and records max_tokens."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.budgets = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.budgets.append(kwargs["max_tokens"])
        content, finish = self.answers.pop(0)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish)])


def _client(*answers):
    fake = ScriptedOpenAI(*answers)
    return LlmClient(SETTINGS, openai_client=fake), fake


def test_complete_answer_is_returned_without_retry():
    client, fake = _client(('{"name": "Jordan"}', "stop"))
    assert client.complete_json([{"role": "user", "content": "x"}]) == '{"name": "Jordan"}'
    assert fake.budgets == [4096]


def test_cut_off_answer_is_retried_with_a_bigger_budget():
    client, fake = _client(('{"name": "Jor', "length"), ('{"name": "Jordan"}', "stop"))
    assert client.complete_json([{"role": "user", "content": "x"}]) == '{"name": "Jordan"}'
    assert fake.budgets == [4096, 4096 * llm_module.TRUNCATION_RETRY_FACTOR]


def test_retry_budget_is_capped():
    client, fake = _client(('{"a', "length"), ('{"a": 1}', "stop"))
    client.complete_json([{"role": "user", "content": "x"}], max_tokens=8000)
    assert fake.budgets == [8000, llm_module.MAX_RETRY_TOKENS]


def test_still_cut_off_after_the_retry_raises_a_clear_error():
    client, fake = _client(('{"a', "length"), ('{"a": ', "length"))
    with pytest.raises(LlmError, match="cut off"):
        client.complete_json([{"role": "user", "content": "x"}])
    assert len(fake.budgets) == 2  # exactly one retry


def test_no_retry_when_already_at_the_cap():
    client, fake = _client(('{"a', "length"))
    with pytest.raises(LlmError, match="cut off"):
        client.complete_json([{"role": "user", "content": "x"}], max_tokens=llm_module.MAX_RETRY_TOKENS)
    assert fake.budgets == [llm_module.MAX_RETRY_TOKENS]


def test_missing_finish_reason_is_treated_as_complete():
    fake = ScriptedOpenAI()
    fake.chat = SimpleNamespace(completions=SimpleNamespace(create=lambda **kw: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok": true}'))])))
    assert LlmClient(SETTINGS, openai_client=fake).complete_json([]) == '{"ok": true}'
