"""Shared state for CareerPilot — the only module that touches st.session_state.

All pages and the sidebar read and write the current profile and the
selected job through this module, so the session keys stay consistent and
defaults live in one place.
"""

from __future__ import annotations

import streamlit as st

#: st.session_state key storing the id of the loaded profile (None = none loaded).
CURRENT_PROFILE_ID_KEY = "current_profile_id"

#: st.session_state key storing the job selected on the Jobs/Matches pages.
SELECTED_JOB_KEY = "selected_job"


def get_current_profile_id() -> int | None:
    """Return the loaded profile id, or None when no profile is loaded."""
    return st.session_state.get(CURRENT_PROFILE_ID_KEY)


def set_current_profile_id(profile_id: int | None) -> None:
    """Remember the loaded profile id; pass None to clear it."""
    st.session_state[CURRENT_PROFILE_ID_KEY] = profile_id


def has_profile() -> bool:
    """True when a profile id is set (drives the shared sidebar indicator)."""
    return get_current_profile_id() is not None


def get_selected_job() -> dict | None:
    """Return the job selected on the Jobs/Matches pages, or None."""
    return st.session_state.get(SELECTED_JOB_KEY)


def set_selected_job(job: dict | None) -> None:
    """Remember the selected job; pass None to clear the selection."""
    st.session_state[SELECTED_JOB_KEY] = job


# --- processed-upload bookkeeping -------------------------------------------


_PROCESSED_UPLOADS_KEY = "processed_resume_uploads"


def is_resume_upload_processed(file_id: str) -> bool:
    """True when this resume upload was already extracted and stored."""
    return file_id in st.session_state.get(_PROCESSED_UPLOADS_KEY, ())


def mark_resume_upload_processed(file_id: str) -> None:
    """Remember an upload so the next rerun does not store it again."""
    processed = st.session_state.setdefault(_PROCESSED_UPLOADS_KEY, set())
    processed.add(file_id)


# --- T08: draft profile built from resume + LinkedIn --------------------------


#: st.session_state key holding the last AI-built profile (dict) while the
#: user reviews and edits it in the form before saving.
DRAFT_PROFILE_KEY = "draft_profile"

#: st.session_state key holding the inferred target roles (list of dicts)
#: while the user confirms/removes them via the pills widget.
DRAFT_ROLES_KEY = "draft_roles"


def get_draft_profile() -> dict | None:
    """Return the latest AI-built profile dict, or None."""
    return st.session_state.get(DRAFT_PROFILE_KEY)


def set_draft_profile(profile: dict | None) -> None:
    """Remember the built profile for the editable form; None clears it.

    Setting a draft also clears the stale flag — a fresh build (or a
    restored one) always matches the current uploads.
    """
    st.session_state.pop(DRAFT_STALE_KEY, None)
    if profile is None:
        st.session_state.pop(DRAFT_PROFILE_KEY, None)
    else:
        st.session_state[DRAFT_PROFILE_KEY] = profile


def get_draft_roles() -> list[dict] | None:
    """Return the inferred target roles (list of dicts), or None."""
    return st.session_state.get(DRAFT_ROLES_KEY)


def set_draft_roles(roles: list[dict] | None) -> None:
    """Remember the inferred roles for the pills; None clears them."""
    if roles is None:
        st.session_state.pop(DRAFT_ROLES_KEY, None)
    else:
        st.session_state[DRAFT_ROLES_KEY] = roles


#: True when a new resume upload landed after the last build — the stored
#: draft no longer matches the uploaded file, so it must not be restored.
DRAFT_STALE_KEY = "draft_stale"


def is_draft_stale() -> bool:
    """True when the resume changed since the draft was built."""
    return bool(st.session_state.get(DRAFT_STALE_KEY))


def mark_draft_stale() -> None:
    """Remember that the uploaded resume changed (invalidates the draft)."""
    st.session_state[DRAFT_STALE_KEY] = True


# --- T12: cover-letter draft in session -------------------------------------

#: st.session_state keys holding the generated letter's metadata while the
#: user edits it. The letter text itself lives in the text-area widget state.
_COVER_LETTER_ITEMS_KEY = "cover_letter_items"
_COVER_LETTER_DOC_ID_KEY = "cover_letter_document_id"
_COVER_LETTER_JOB_ID_KEY = "cover_letter_job_id"


def get_cover_letter_items() -> list[str]:
    """Return the resume items the last generated letter said it used."""
    return st.session_state.get(_COVER_LETTER_ITEMS_KEY, [])


def set_cover_letter_items(items: list[str]) -> None:
    """Remember which resume items the letter used (shown under the letter)."""
    st.session_state[_COVER_LETTER_ITEMS_KEY] = list(items)


def get_cover_letter_document_id() -> int | None:
    """Return the stored draft row the editor is currently attached to."""
    return st.session_state.get(_COVER_LETTER_DOC_ID_KEY)


def set_cover_letter_document_id(document_id: int | None) -> None:
    """Remember the draft row so 'Save edited version' can update it."""
    if document_id is None:
        st.session_state.pop(_COVER_LETTER_DOC_ID_KEY, None)
    else:
        st.session_state[_COVER_LETTER_DOC_ID_KEY] = document_id


def get_cover_letter_job_id() -> int | None:
    """Return the job the editor's letter was written for (None = none yet)."""
    return st.session_state.get(_COVER_LETTER_JOB_ID_KEY)


def set_cover_letter_job_id(job_id: int | None) -> None:
    """Remember which job the drafted letter belongs to."""
    if job_id is None:
        st.session_state.pop(_COVER_LETTER_JOB_ID_KEY, None)
    else:
        st.session_state[_COVER_LETTER_JOB_ID_KEY] = job_id


def clear_cover_letter() -> None:
    """Forget the drafted letter (used when the selected job changes)."""
    for key in (
        _COVER_LETTER_ITEMS_KEY,
        _COVER_LETTER_DOC_ID_KEY,
        _COVER_LETTER_JOB_ID_KEY,
    ):
        st.session_state.pop(key, None)


# --- T24: meeting-insights draft in session ---------------------------------


#: st.session_state key holding the AI-suggested read of one meeting as an
#: editable dict (meeting_id, contact_id, summary, action_items, referral
#: status, next step, follow-up date). Nothing is persisted until the user
#: submits the editable form.
MEETING_INSIGHTS_KEY = "meeting_insights"


def get_meeting_insights() -> dict | None:
    """Return the suggested meeting insights awaiting confirmation, or None."""
    return st.session_state.get(MEETING_INSIGHTS_KEY)


def set_meeting_insights(insights: dict | None) -> None:
    """Remember the suggested insights for the editable form; None clears."""
    if insights is None:
        st.session_state.pop(MEETING_INSIGHTS_KEY, None)
    else:
        st.session_state[MEETING_INSIGHTS_KEY] = insights


def clear_meeting_insights() -> None:
    """Forget pending meeting insights (after save or when switching views)."""
    st.session_state.pop(MEETING_INSIGHTS_KEY, None)


# --- Tracker: two-step remove confirmation -------------------------------------


# --- T25: expansion suggestions in session -----------------------------------

#: st.session_state key mapping a target company to its generated
#: expansion payload ({people: [...], connection_message}) so the Expand
#: network tab can re-render suggestions between reruns instead of
#: regenerating (and re-billing the LLM) on every interaction.
_EXPANSION_RESULTS_KEY = "expansion_results"


def get_expansion_results() -> dict:
    """Return {company: expansion payload} for every suggested gap."""
    return st.session_state.get(_EXPANSION_RESULTS_KEY, {})


def set_expansion_result(company: str, payload: dict) -> None:
    """Remember the generated suggestions for one company."""
    st.session_state.setdefault(_EXPANSION_RESULTS_KEY, {})[company] = payload


def clear_expansion_results() -> None:
    """Forget all generated expansion suggestions."""
    st.session_state.pop(_EXPANSION_RESULTS_KEY, None)


#: st.session_state key holding the application id awaiting "Confirm remove".
PENDING_REMOVAL_KEY = "tracker_pending_removal"


def get_pending_removal() -> int | None:
    """Return the application id the user asked to remove, or None."""
    return st.session_state.get(PENDING_REMOVAL_KEY)


def set_pending_removal(application_id: int | None) -> None:
    """Remember which application awaits confirmation; None cancels."""
    if application_id is None:
        st.session_state.pop(PENDING_REMOVAL_KEY, None)
    else:
        st.session_state[PENDING_REMOVAL_KEY] = application_id


# --- task 09: last job-search run (criteria + results) ----------------------

_SEARCH_RESULTS_KEY = "job_search_results"


def set_search_results(criteria: dict, jobs: list[dict]) -> None:
    """Remember the last applied criteria and their results for re-renders."""
    st.session_state[_SEARCH_RESULTS_KEY] = {"criteria": criteria, "jobs": jobs}


def get_search_results() -> tuple[dict | None, list[dict]]:
    """Return ``(criteria, jobs)`` from the last search, or ``(None, [])``."""
    data = st.session_state.get(_SEARCH_RESULTS_KEY)
    if not data:
        return None, []
    return data["criteria"], data["jobs"]


def clear_search_results() -> None:
    """Forget the last search so the page shows its empty state again."""
    st.session_state.pop(_SEARCH_RESULTS_KEY, None)


# --- T22: contact draft awaiting review on the Networking page ----------------


DRAFT_CONTACT_KEY = "draft_contact"


def get_draft_contact() -> dict | None:
    """Return the extracted, not-yet-saved contact draft, or None."""
    return st.session_state.get(DRAFT_CONTACT_KEY)


def set_draft_contact(draft: dict | None) -> None:
    """Remember the contact draft for the preview form; None clears it."""
    if draft is None:
        st.session_state.pop(DRAFT_CONTACT_KEY, None)
    else:
        st.session_state[DRAFT_CONTACT_KEY] = draft


# --- task 14: career-chat history --------------------------------------------


_CHAT_HISTORY_KEY = "chat_history"


def get_chat_history() -> list[dict]:
    """The messages so far: ``[{"role": "user"|"assistant", "content": str}]``."""
    return list(st.session_state.get(_CHAT_HISTORY_KEY) or ())


def add_chat_message(role: str, content: str) -> None:
    """Append one message to the chat history."""
    if role not in ("user", "assistant"):
        raise ValueError(f"Unknown chat role {role!r}; expected 'user' or 'assistant'")
    st.session_state.setdefault(_CHAT_HISTORY_KEY, []).append(
        {"role": role, "content": content}
    )


def clear_chat() -> None:
    """Drop the whole conversation (the 'Clear chat' button)."""
    st.session_state.pop(_CHAT_HISTORY_KEY, None)


# --- task 23: contact selected on the Networking page -------------------------


SELECTED_CONTACT_KEY = "selected_contact_id"


def get_selected_contact_id() -> int | None:
    """The contact currently open in the Networking detail tab, or None."""
    return st.session_state.get(SELECTED_CONTACT_KEY)


def set_selected_contact_id(contact_id: int | None) -> None:
    """Remember which contact the detail tab shows; None clears it."""
    if contact_id is None:
        st.session_state.pop(SELECTED_CONTACT_KEY, None)
    else:
        st.session_state[SELECTED_CONTACT_KEY] = contact_id


# --- Profile page: "Build profile with AI" in progress -------------------------


#: st.session_state key set when the user clicks "Build profile with AI";
#: while it is set the button is disabled so a second click cannot restart
#: the (slow) build.
PROFILE_BUILD_KEY = "profile_build_requested"


def request_profile_build() -> None:
    """on_click callback for the build button: mark a build as requested."""
    st.session_state[PROFILE_BUILD_KEY] = True


def is_profile_build_requested() -> bool:
    """True from the click until the build finishes (or is interrupted)."""
    return bool(st.session_state.get(PROFILE_BUILD_KEY))


def clear_profile_build() -> None:
    """Re-enable the build button."""
    st.session_state.pop(PROFILE_BUILD_KEY, None)


# --- Drafts page: generation in progress ----------------------------------------


def _draft_request_key(kind: str) -> str:
    return f"draft_generation_requested_{kind}"


def request_draft_generation(kind: str) -> None:
    """on_click callback for a Drafts "Generate" button (kind: cover_letter / resume_suggestions)."""
    st.session_state[_draft_request_key(kind)] = True


def is_draft_generation_requested(kind: str) -> bool:
    """True from the click until that generation finishes (or is interrupted)."""
    return bool(st.session_state.get(_draft_request_key(kind)))


def clear_draft_generation(kind: str) -> None:
    """Re-enable the Generate button for *kind*."""
    st.session_state.pop(_draft_request_key(kind), None)
