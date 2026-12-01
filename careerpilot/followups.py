"""Follow-up email hooks for the Networking page (tasks 24/25).

Task 24 (drafting) and task 25 (send integration) are not built yet. The
queue on the Networking page calls into this module so the UI is ready: the
draft button returns the stored draft when one exists, and reports None
(→ placeholder notice) until task 24 generates one. Marking sent/skipped is
implemented now because it is plain state, not a sending action.
"""

from __future__ import annotations

import sqlite3

from careerpilot import repository

__all__ = [
    "TASK24_PLACEHOLDER",
    "open_follow_up_draft",
]

#: What the "Open draft" button shows until task 24 generates real emails.
TASK24_PLACEHOLDER = (
    "Follow-up email drafts land with task 24 — the queue and the "
    "sent/skipped buttons are already wired."
)


def open_follow_up_draft(
    conn: sqlite3.Connection, follow_up_id: int
) -> str | None:
    """Return the stored draft email for a follow-up, or None when unavailable.

    Task 24 will generate the draft here (LLM grounded in the meeting
    notes and store it via ``repository.set_follow_up_draft``); until then
    it returns whatever draft is stored, or None so the page can show the
    placeholder note.
    """
    follow_up = repository.get_follow_up(conn, follow_up_id)
    if follow_up is None:
        return None
    return follow_up.get("draft") or None