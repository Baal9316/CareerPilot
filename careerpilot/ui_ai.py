"""Buttons and progress feedback for slow AI actions (often 20-90 seconds).

Pattern: the click only records the request (``on_click``); the AI call then
runs with the button shown disabled, so a second click cannot restart it, and
the button is re-enabled when the run ends. If the run is interrupted (another
widget is used) or fails, the caller's ``finally`` clears the request.

    slot, requested = ai_button("match", "Run match", "run_match_btn", "Matching…")
    if requested:
        try:
            ...  # the slow call, wrapped in AiProgress
        finally:
            state.clear_ai_run("match")
        reenable(slot, "match", "Run match", "run_match_btn")
"""

from __future__ import annotations

import streamlit as st

from careerpilot import state

__all__ = ["AiProgress", "ai_button", "reenable"]

WAIT_NOTE = "The AI is working — please wait, clicking again is not needed."


def ai_button(kind: str, label: str, key: str, busy_label: str) -> tuple[object, bool]:
    """Show the button (disabled with *busy_label* while a requested run is due).

    Returns the button's slot and whether the requested run should happen now.
    """
    slot = st.empty()
    requested = state.is_ai_run_requested(kind)
    if requested:
        slot.button(busy_label, key=f"{key}_busy", disabled=True)
    else:
        slot.button(label, key=key, on_click=state.request_ai_run, args=(kind,))
    return slot, requested


def reenable(slot, kind: str, label: str, key: str) -> None:
    """Put the enabled button back in *slot* after the run."""
    slot.button(label, key=key, on_click=state.request_ai_run, args=(kind,))


class AiProgress:
    """A progress bar for one slow AI call; always remove it with :meth:`close`."""

    def __init__(self, first_step: str) -> None:
        self._bar = st.progress(0.05, text=first_step)

    def step(self, text: str, done: float) -> None:
        self._bar.progress(done, text=text)

    def close(self) -> None:
        self._bar.empty()
