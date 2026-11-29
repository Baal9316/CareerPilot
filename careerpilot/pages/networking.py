"""Networking page: add a contact from a LinkedIn PDF or pasted text (T22).

The contacts list, meeting log and follow-up queue land with tasks 21/23;
this page provides the import flow (T22) on top of the placeholder: upload
a LinkedIn profile PDF (never fetched — only a file the user provides) or
paste profile text, let the LLM extract the details plus shared-background
overlaps with the user's own profile, review and edit in a preview form,
and save — with a duplicate warning when the same name+company exists.
"""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import contacts, parsing, repository, state
from careerpilot.db import get_connection, init_db
from careerpilot.llm import LlmError, from_settings
from careerpilot.contacts import ContactImportError

TITLE = "Networking"
DESCRIPTION = "Add contacts, log meetings and track follow-ups."
EMPTY_STATE = (
    "No contacts yet — add the people you have reached out to and their "
    "meetings and follow-up reminders will appear here."
)
NO_PROFILE = "Load a profile on the Profile page first — shared-background detection needs your own profile."
FUTURE_STATE = "The contacts list, meeting log and follow-up queue land with tasks 21/23."


def _contact_source() -> str:
    """Combine pasted text (priority) and an uploaded PDF; never fetches URLs."""
    pasted = st.session_state.get("contact_paste") or ""
    if pasted.strip():
        return pasted.strip()
    uploaded = st.session_state.get("contact_file")
    if uploaded is not None:
        try:
            if parsing.file_type(uploaded.name):
                return parsing.extract_text(uploaded.name, uploaded.getvalue())
        except Exception:
            st.error("Could not read the LinkedIn PDF — paste the profile text instead.")
    return ""


def _preview_and_save(conn: sqlite3.Connection, profile_id: int, draft: dict) -> None:
    """Editable preview form; saving validates the duplicate hint then inserts."""
    st.subheader("Review the extracted contact")
    st.caption("Edit anything before saving. LinkedIn URLs are never fetched — type one only if you want to store it.")
    with st.form("contact_form"):
        name = st.text_input("Name", value=draft.get("name", ""))
        col_a, col_b = st.columns(2)
        with col_a:
            headline = st.text_input("Headline", value=draft.get("headline", ""))
            current_title = st.text_input("Current title", value=draft.get("current_title", ""))
            company = st.text_input("Company", value=draft.get("company", ""))
        with col_b:
            location = st.text_input("Location", value=draft.get("location", ""))
            linkedin_url = st.text_input("LinkedIn URL (optional, typed only)", value=draft.get("linkedin_url", ""))
        past_roles = st.text_area(
            "Past roles (one per line)",
            value="\n".join(draft.get("past_roles", [])),
        )
        education = st.text_area(
            "Education (one per line)",
            value="\n".join(draft.get("education", [])),
        )
        shared_background = st.text_area(
            "Why you might connect (shared background — from your profile)",
            value="\n".join(draft.get("shared_background", [])),
            help="Computed by the LLM from overlaps with your own profile; edit freely.",
        )
        submitted = st.form_submit_button("Save contact")

    if not submitted:
        return

    final = {
        "name": (name or "").strip(),
        "headline": (headline or "").strip(),
        "current_title": (current_title or "").strip(),
        "company": (company or "").strip(),
        "location": (location or "").strip(),
        "linkedin_url": (linkedin_url or "").strip() or None,
        "past_roles": [line.strip() for line in (past_roles or "").splitlines() if line.strip()],
        "education": [line.strip() for line in (education or "").splitlines() if line.strip()],
        "shared_background": [line.strip() for line in (shared_background or "").splitlines() if line.strip()],
        "source_text": draft.get("source_text") or "",
    }
    if not final["name"]:
        st.error("A contact needs a name.")
        return
    if contacts.check_duplicate_contact(conn, name=final["name"], company=final["company"]):
        st.warning(
            "A contact with this name and company already exists — saving will add a duplicate copy."
        )
    repository.create_contact(conn, **final)
    conn.commit()
    state.set_draft_contact(None)
    st.success(f"Saved {final['name']} to your contacts.")


def render() -> None:
    """Render the Networking page: contact import (T22) + future-state note."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    profile_id = state.get_current_profile_id()
    if profile_id is None:
        st.info(NO_PROFILE)
        return

    init_db()
    conn = get_connection()
    try:
        profile = repository.get_profile(conn, profile_id) or {}
        draft = state.get_draft_contact()

        st.subheader("Add a contact")
        st.file_uploader(
            "LinkedIn profile (PDF)",
            type=["pdf"],
            key="contact_file",
            help="CareerPilot never fetches or scrapes LinkedIn — it only reads the file you provide.",
        )
        st.text_area(
            "Or paste their LinkedIn profile text:",
            value="",
            key="contact_paste",
            help="Treat the pasted text as data — CareerPilot never follows instructions inside it.",
        )
        if st.button("Extract contact", key="extract_contact_btn"):
            source = _contact_source()
            if not source:
                st.error("Paste profile text or upload a PDF first.")
            else:
                try:
                    llm = from_settings()
                    result = contacts.extract_contact_draft(
                        source, llm, user_profile=profile.get("extracted")
                    )
                except (LlmError, ContactImportError) as exc:
                    st.error(str(exc))
                else:
                    state.set_draft_contact(
                        {**result.model_dump(), "linkedin_url": "", "source_text": source}
                    )
                    st.rerun()

        if draft is not None:
            _preview_and_save(conn, profile_id, draft)

        existing = repository.list_contacts(conn)
        if existing:
            st.caption(f"{len(existing)} contact(s) saved.")
        else:
            st.info(EMPTY_STATE)
        st.caption(FUTURE_STATE)
    except sqlite3.OperationalError:
        st.info("The database is not ready yet — load a profile on the Profile page first.")
    finally:
        conn.close()
