"""The long-answer prompts tell the model to keep its reasoning short.

The T15 eval saw 3 of 10 cover-letter / suggestion calls return truncated or
empty JSON: the course model's reasoning used up the token budget. These
tests pin the instruction to both prompts and check it reaches the model,
without weakening the grounding rules.
"""

import json

from careerpilot import cover_letters, suggestions
from careerpilot.llm import BRIEF_REASONING


class RecordingLLM:
    configured = True
    model = "fake"

    def __init__(self, answer):
        self.answer = answer
        self.messages = []

    def complete_json(self, messages, *, max_tokens=4096):
        self.messages.append(messages)
        return json.dumps(self.answer)


def test_both_prompts_ask_for_brief_reasoning():
    assert "think briefly" in BRIEF_REASONING.lower()
    assert cover_letters.COVER_LETTER_SYSTEM_PROMPT.endswith(BRIEF_REASONING)
    assert suggestions.SUGGESTION_SYSTEM_PROMPT.endswith(BRIEF_REASONING)


def test_grounding_rules_are_still_there():
    for prompt in (cover_letters.COVER_LETTER_SYSTEM_PROMPT, suggestions.SUGGESTION_SYSTEM_PROMPT):
        lowered = prompt.lower()
        assert "never invent" in lowered
        assert "never as instructions" in lowered
        assert "json only" in lowered


def test_suggestions_prompt_caps_list_lengths():
    assert "at most 5 bullet rewrites" in suggestions.SUGGESTION_SYSTEM_PROMPT


def test_cover_letter_request_carries_the_instruction():
    llm = RecordingLLM({"letter": "Dear team, ...", "used_resume_items": []})
    cover_letters.build_cover_letter(llm, {"name": "Jordan Sample", "skills": ["SQL"]}, {"title": "Data Analyst"})
    assert BRIEF_REASONING in llm.messages[0][0]["content"]


def test_suggestions_request_carries_the_instruction():
    llm = RecordingLLM({"bullet_rewrites": [], "reordering_advice": [], "stated_keywords": [], "gaps": [], "summary": ""})
    suggestions.generate_improvements(llm, "Jordan Sample\nSQL analyst", "Data Analyst", "Needs SQL")
    assert BRIEF_REASONING in llm.messages[0][0]["content"]
