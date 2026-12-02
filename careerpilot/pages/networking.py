"""Networking page: contacts, meetings and follow-ups (tasks 21/22/23).

Three tabs:
- **Contacts**: searchable list, filterable by company and referral status,
  plus the task-22 import flow — LinkedIn PDF or pasted text → LLM
  extraction → editable preview → save (with duplicate warning).
- **Contact details**: profile fields, shared background, meeting timeline,
  current outcome (referral status, next step, linked application), a
  "Log meeting" form (date, type, free-form notes) and a follow-up scheduler.
- **Follow-ups**: the queue sorted by due date with overdue items
  highlighted; "Open draft" hooks task 24 (placeholder until then) and
  mark-sent/skipped work today.

The referral badge on the Tracker page reads the same outcome data via
``repository.referral_statuses`` (the task-21 query).
"""

from __future__ import annotations

import sqlite3
from datetime import date

import streamlit as st

from careerpilot import contacts, followups, gaps, parsing, repository, state
from careerpilot.contacts import ContactImportError
from careerpilot.db import get_connection, init_db
from careerpilot.llm import LlmError, from_settings
from careerpilot.repository import CONTACT_REFERRAL_STATUSES, MEETING_TYPES
from careerpilot.ui_ai import WAIT_NOTE
from careerpilot.ui_text import md_safe

TITLE = "Networking"
DESCRIPTION = "Contacts, meetings, follow-ups and outreach."
EMPTY_STATE = (
    "No contacts yet — add someone via a LinkedIn profile PDF or pasted text, "
    "then log meetings, follow-ups and outreach here."
)
NO_PROFILE = "Load a profile on the Profile page first — shared-background detection needs your own profile."
NO_LINKED_APP = "— none —"

REFERRAL_LABELS = {
    "none": "None",
    "discussed": "Discussed",
    "offered": "Offered",
    "requested": "Requested",
    "submitted": "Submitted",
}
MEETING_TYPE_LABELS = {
    "coffee_chat": "Coffee chat",
    "informational_interview": "Informational interview",
    "event": "Event",
    "other": "Other",
}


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
    st.success(md_safe(f"Saved {final['name']} to your contacts."))


def _add_contact_flow(conn: sqlite3.Connection, profile: dict) -> None:
    """Task-22 import flow: paste or upload, extract, preview and save."""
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
                with st.spinner(f"Reading the profile… usually 20–60 seconds. {WAIT_NOTE}"):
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

    draft = state.get_draft_contact()
    if draft is not None:
        _preview_and_save(conn, 0, draft)


def _render_contacts_tab(conn: sqlite3.Connection, profile: dict) -> None:
    """Searchable, filterable contact list + the import flow."""
    _add_contact_flow(conn, profile)

    contacts_list = repository.list_contacts(conn)
    if not contacts_list:
        st.info(EMPTY_STATE)
        return

    st.subheader("Your contacts")
    companies = sorted({c["company"] for c in contacts_list if c.get("company")})
    col_q, col_c, col_r = st.columns([2, 1, 1])
    query = col_q.text_input(
        "Search contacts",
        placeholder="Name, title or company…",
        key="search_contacts",
    )
    company_filter = col_c.multiselect("Company", options=companies)
    status_filter = col_r.multiselect(
        "Referral status",
        options=list(REFERRAL_LABELS),
        format_func=REFERRAL_LABELS.get,
    )

    def matches(contact: dict) -> bool:
        if query and query.casefold() not in " ".join(
            str(contact.get(key) or "") for key in ("name", "current_title", "company")
        ).casefold():
            return False
        if company_filter and contact.get("company") not in company_filter:
            return False
        if status_filter and (contact.get("referral_status") or "none") not in status_filter:
            return False
        return True

    filtered = [c for c in contacts_list if matches(c)]
    st.caption(f"Showing {len(filtered)} of {len(contacts_list)} contacts")
    for contact in filtered:
        with st.container(border=True):
            col_main, col_btn = st.columns([4, 1], vertical_alignment="center")
            with col_main:
                suffix = f" — {contact.get('current_title')}" if contact.get("current_title") else ""
                st.markdown(md_safe(f"**{contact['name']}**{suffix}"))
                st.caption(
                    f"{contact.get('company') or 'No company'} · {contact.get('location') or '—'} · "
                    f"referral: {REFERRAL_LABELS.get(contact.get('referral_status') or 'none')}"
                )
            with col_btn:
                if st.button("Details", key=f"contact_details_{contact['id']}"):
                    state.set_selected_contact_id(contact["id"])
                    st.rerun()


def _render_detail_tab(conn: sqlite3.Connection, profile_id: int) -> None:
    """One contact: fields, shared background, timeline, outcome and log form."""
    contacts_list = repository.list_contacts(conn)
    if not contacts_list:
        st.info(EMPTY_STATE)
        return
    options = [c["id"] for c in contacts_list]
    labels = {c["id"]: f"{c['name']} — {c.get('company') or 'no company'}" for c in contacts_list}
    selected = state.get_selected_contact_id()
    if selected not in options:
        selected = options[0]
    chosen = st.selectbox(
        "Contact",
        options=options,
        index=options.index(selected),
        format_func=lambda cid: labels[cid],
        key="detail_contact_pick",
    )
    state.set_selected_contact_id(chosen)
    contact = repository.get_contact(conn, chosen)
    if contact is None:
        st.error("That contact no longer exists.")
        return

    st.markdown(md_safe(f"## {contact['name']}"))
    if contact.get("headline"):
        st.caption(contact["headline"])
    if contact.get("linkedin_url"):
        st.link_button("LinkedIn profile ↗", contact["linkedin_url"])

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown(md_safe(f"**Current title:** {contact.get('current_title') or '—'}"))
        st.markdown(md_safe(f"**Location:** {contact.get('location') or '—'}"))
    with col_b:
        st.markdown(md_safe(f"**Company:** {contact.get('company') or '—'}"))
        st.markdown(
            f"**Referral:** {REFERRAL_LABELS.get(contact.get('referral_status') or 'none')}"
        )
    with st.expander("Past roles, education and shared background"):
        if contact.get("past_roles"):
            st.markdown("**Past roles**")
            for role in contact["past_roles"]:
                st.markdown(md_safe(f"- {role}"))
        if contact.get("education"):
            st.markdown("**Education**")
            for entry in contact["education"]:
                st.markdown(md_safe(f"- {entry}"))
        if contact.get("shared_background"):
            st.markdown("**Shared background**")
            for item in contact["shared_background"]:
                st.markdown(md_safe(f"- {item}"))
        if not (contact.get("past_roles") or contact.get("education") or contact.get("shared_background")):
            st.caption("Nothing beyond the basics recorded yet.")

    with st.form("contact_outcome"):
        st.subheader("Current outcome")
        apps = repository.list_applications(conn, profile_id=profile_id)
        app_options = [None, *[a["id"] for a in apps]]
        app_labels = {None: NO_LINKED_APP, **{a["id"]: f"{a['job_title']} ({a['status']})" for a in apps}}
        current_link = contact.get("linked_application_id")
        if current_link not in app_options:
            current_link = None
        linked = st.selectbox(
            "Linked application",
            options=app_options,
            format_func=lambda app_id: app_labels.get(app_id, app_id),
            index=app_options.index(current_link),
        )
        next_step = st.text_input("Next step", value=contact.get("next_step") or "")
        referral = st.selectbox(
            "Referral status",
            options=CONTACT_REFERRAL_STATUSES,
            format_func=REFERRAL_LABELS.get,
            index=CONTACT_REFERRAL_STATUSES.index(contact.get("referral_status") or "none"),
        )
        if st.form_submit_button("Save outcome"):
            repository.update_contact_outcome(
                conn,
                contact["id"],
                referral_status=referral,
                next_step=next_step or None,
                linked_application_id=linked,
            )
            st.success("Outcome saved.")
            st.rerun()

    st.subheader("Log a meeting")
    with st.form("log_meeting"):
        meeting_date_widget = st.date_input("Date", value=date.today())
        meeting_type = st.selectbox(
            "Type",
            options=MEETING_TYPES,
            format_func=MEETING_TYPE_LABELS.get,
        )
        notes = st.text_area("Notes (free-form)", placeholder="What was discussed, who to follow up with…")
        if st.form_submit_button("Log meeting"):
            repository.add_meeting(
                conn,
                contact_id=contact["id"],
                meeting_date=meeting_date_widget.isoformat(),
                meeting_type=meeting_type,
                notes=(notes or "").strip() or None,
            )
            st.success("Meeting logged.")
            st.rerun()

    st.subheader("Meeting history")
    meetings = repository.list_meetings(conn, contact_id=contact["id"])
    if not meetings:
        st.caption("No meetings logged yet.")
    for meeting in meetings:
        st.markdown(
            f"**{meeting['meeting_date']}** · {MEETING_TYPE_LABELS.get(meeting['meeting_type'], meeting['meeting_type'])}"
        )
        if meeting.get("notes"):
            st.markdown(md_safe(meeting["notes"]))
        if meeting.get("summary"):
            st.caption(md_safe(f"Summary: {meeting['summary']}"))
        if meeting.get("action_items"):
            st.caption(md_safe("Action items: " + " • ".join(meeting["action_items"])))
        if meeting.get("outcome"):
            st.caption(md_safe(f"Outcome: {meeting['outcome']}"))
        if meeting.get("notes") and not meeting.get("summary"):
            if st.button("Summarize with AI", key=f"summarize_meeting_{meeting['id']}"):
                try:
                    with st.spinner(f"Summarizing the meeting… usually 20–60 seconds. {WAIT_NOTE}"):
                        llm = from_settings()
                        insights = followups.summarize_meeting(
                            llm,
                            contact,
                            meeting["notes"],
                            meeting_date=meeting["meeting_date"],
                            meeting_type=meeting["meeting_type"],
                        )
                except (LlmError, followups.FollowUpError) as exc:
                    st.error(str(exc))
                else:
                    state.set_meeting_insights(
                        {
                            "meeting_id": meeting["id"],
                            "contact_id": contact["id"],
                            "summary": insights.summary,
                            "action_items": insights.action_items,
                            "referral_status": insights.suggested_referral_status,
                            "next_step": insights.suggested_next_step,
                            "follow_up_date": insights.suggested_follow_up_date,
                        }
                    )
                    st.rerun()

    pending = state.get_meeting_insights()
    if pending and pending.get("contact_id") == contact["id"]:
        st.subheader("Suggested insights — review and edit before saving")
        st.caption("Nothing is saved until you confirm. The AI read the notes; you stay in control.")
        with st.form("confirm_meeting_insights"):
            summary = st.text_area(
                "Summary (2-3 sentences)", value=pending.get("summary", ""), height=110
            )
            action_items = st.text_area(
                "Action items (one per line)",
                value="\n".join(pending.get("action_items", [])),
            )
            col_a, col_b = st.columns(2)
            with col_a:
                referral = st.selectbox(
                    "Referral status",
                    options=CONTACT_REFERRAL_STATUSES,
                    format_func=REFERRAL_LABELS.get,
                    index=CONTACT_REFERRAL_STATUSES.index(
                        pending.get("referral_status") or "none"
                    ),
                )
            with col_b:
                suggested_date = (pending.get("follow_up_date") or "").strip()
                try:
                    default_date = date.fromisoformat(suggested_date)
                except ValueError:
                    default_date = date.today()
                follow_up_date = st.date_input(
                    "Suggested follow-up date (schedules one)",
                    value=default_date,
                    help="A follow-up with this due date will be scheduled on save.",
                )
            next_step = st.text_input("Next step", value=pending.get("next_step", ""))
            st.caption(
                "Referral status and next step also update this contact's outcome card; "
                "a follow-up is scheduled for the date above."
            )
            saved = st.form_submit_button("Save confirmed insights")

        if saved:
            meeting_id = pending["meeting_id"]
            repository.update_meeting_insights(
                conn,
                meeting_id,
                summary=(summary or "").strip() or None,
                action_items=[line.strip() for line in (action_items or "").splitlines() if line.strip()],
                outcome=(next_step or "").strip() or None,
            )
            repository.update_contact_outcome(
                conn,
                contact["id"],
                referral_status=referral,
                next_step=(next_step or "").strip() or None,
            )
            repository.create_follow_up(
                conn, contact_id=contact["id"], due_date=follow_up_date.isoformat()
            )
            state.clear_meeting_insights()
            st.success("Insights saved — summary updated and a follow-up scheduled.")
            st.rerun()

    st.subheader("Follow-up")
    with st.form("schedule_follow_up"):
        due = st.date_input("Due date", value=date.today())
        if st.form_submit_button("Schedule follow-up"):
            repository.create_follow_up(conn, contact_id=contact["id"], due_date=due.isoformat())
            st.success("Follow-up scheduled — see the Follow-ups tab.")
            st.rerun()


def _render_followups_tab(conn: sqlite3.Connection) -> None:
    """The follow-up queue: due-date order, overdue highlighted, draft emails."""
    queue = repository.list_follow_ups(conn)
    if not queue:
        st.info(
            "No follow-ups scheduled yet — open a contact's details and "
            "schedule one with a due date."
        )
        return
    st.caption("Sorted by due date — overdue items are highlighted.")
    today = date.today().isoformat()
    for item in queue:
        overdue = item["status"] == "open" and item["due_date"] < today
        with st.container(border=True):
            heading = f"**{item['contact_name']}** — {item['contact_company'] or 'no company'} · due {item['due_date']}"
            if overdue:
                st.warning(md_safe(f"⚠️ OVERDUE — {heading}"))
            else:
                st.markdown(md_safe(heading))
            st.caption(f"Status: {item['status']}")

            col_kind, col_draft, col_sent, col_skip = st.columns([1.6, 1, 1, 1])
            kind = col_kind.selectbox(
                "Email type",
                options=list(followups.FOLLOW_UP_TYPE_LABELS),
                format_func=followups.FOLLOW_UP_TYPE_LABELS.get,
                key=f"fukind_{item['id']}",
                label_visibility="collapsed",
            )
            open_draft = col_draft.button(
                "Open draft",
                key=f"draft_{item['id']}",
                disabled=item["status"] != "open",
                help="Generates a draft from the latest meeting notes, or opens the stored draft.",
            )
            mark_sent = col_sent.button(
                "Mark sent", key=f"sent_{item['id']}", disabled=item["status"] == "sent"
            )
            mark_skip = col_skip.button(
                "Mark skipped", key=f"skip_{item['id']}", disabled=item["status"] == "skipped"
            )

            if open_draft:
                stored = followups.read_follow_up_email(conn, item["id"])
                if stored is None:
                    contact = repository.get_contact(conn, item["contact_id"])
                    meetings = repository.list_meetings(conn, contact_id=item["contact_id"])
                    notes = next((m["notes"] for m in meetings if m.get("notes")), None)
                    if contact is None or not notes:
                        st.info(followups.TASK24_PLACEHOLDER)
                    else:
                        try:
                            with st.spinner(f"Drafting the email… usually 20–60 seconds. {WAIT_NOTE}"):
                                llm = from_settings()
                                draft = followups.draft_follow_up_email(
                                    llm, contact, notes, kind=kind
                                )
                        except (LlmError, followups.FollowUpError) as exc:
                            st.error(str(exc))
                        else:
                            repository.set_follow_up_email(
                                conn,
                                item["id"],
                                subject=draft.subject,
                                body=draft.body,
                            )
                            st.toast("Draft generated — edit it below, then open your mail client.")
                            st.rerun()
            if mark_sent:
                repository.mark_follow_up(conn, item["id"], "sent")
                st.toast("Marked as sent.")
                st.rerun()
            if mark_skip:
                repository.mark_follow_up(conn, item["id"], "skipped")
                st.toast("Marked as skipped.")
                st.rerun()

            stored = followups.read_follow_up_email(conn, item["id"])
            if stored is not None:
                subject, body = stored
                st.caption("Draft saved to SQLite — nothing is sent automatically.")
                with st.form(f"follow_up_editor_{item['id']}"):
                    edited_subject = st.text_input(
                        "Subject", value=subject, key=f"fusub_{item['id']}"
                    )
                    edited_body = st.text_area(
                        "Body", value=body, height=220, key=f"fubod_{item['id']}"
                    )
                    if st.form_submit_button("Save draft"):
                        repository.set_follow_up_email(
                            conn,
                            item["id"],
                            subject=st.session_state.get(f"fusub_{item['id']}", subject),
                            body=st.session_state.get(f"fubod_{item['id']}", body),
                        )
                        st.toast("Draft saved.")
                        st.rerun()
                subject_value = st.session_state.get(f"fusub_{item['id']}", subject)
                body_value = st.session_state.get(f"fubod_{item['id']}", body)
                st.link_button(
                    "Open in mail client",
                    followups.mailto_link(subject_value, body_value),
                    key=f"mailto_{item['id']}",
                )
                st.code(body_value, language=None)
                st.caption("Select the email text above and press Ctrl+C, or use the mail-client link.")


def _render_expand_tab(conn: sqlite3.Connection, profile: dict) -> None:
    """Network-gap analysis (T25, brief): pursued companies without outreach in place."""
    st.subheader("Expand your network")
    applications = repository.list_applications(conn, profile_id=profile["id"])
    contacts_list = repository.list_contacts(conn)
    target_roles = profile.get("target_roles") or []
    network_gaps = gaps.compute_gaps(applications, contacts_list, target_roles)
    if not network_gaps:
        st.info(
            "No gaps found — you have a contact or referral in place at every "
            "company you're pursuing."
        )
        return
    st.caption(
        "Companies you're pursuing without a contact or a live referral — sorted by "
        "how actively you're pursuing them."
    )
    for gap in network_gaps:
        with st.container(border=True):
            heading = f"**{gap.company}**"
            if gap.job_titles:
                heading += f" — pursuing {', '.join(gap.job_titles)}"
            st.markdown(heading)
            st.caption(f"Status: {gap.status} · {gap.reason}")
            if st.button("Suggest who to reach out to", key=f"expand_{gap.company}"):
                try:
                    with st.spinner(f"Finding people to reach out to… usually 20–60 seconds. {WAIT_NOTE}"):
                        llm = from_settings()
                        suggestion = gaps.expansion_suggestions(
                            llm, profile.get("extracted") or {}, gap
                        )
                except (LlmError, gaps.GapError) as exc:
                    st.error(str(exc))
                else:
                    state.set_expansion_result(
                        gap.company,
                        {
                            "people": [person.model_dump() for person in suggestion.people],
                            "connection_message": suggestion.connection_message,
                        },
                    )
                    st.rerun()
            stored = state.get_expansion_results().get(gap.company)
            if stored:
                for person in stored["people"]:
                    why = f" — {person.get('why')}" if person.get("why") else ""
                    st.markdown(f"• **{person['kind']}**{why}")
                st.markdown("**Connection message**")
                st.code(stored["connection_message"], language=None)
                st.caption("Under 300 characters — select it and press Ctrl+C.")


def render() -> None:
    """Render the Networking page: Contacts / Contact details / Follow-ups / Expand."""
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
        tab_contacts, tab_detail, tab_followups, tab_expand = st.tabs(
            ["Contacts", "Contact details", "Follow-ups", "Expand network"]
        )
        with tab_contacts:
            _render_contacts_tab(conn, profile)
        with tab_detail:
            _render_detail_tab(conn, profile_id)
        with tab_followups:
            _render_followups_tab(conn)
        with tab_expand:
            _render_expand_tab(conn, profile)
    except sqlite3.OperationalError as exc:
        st.error(f"Database error: {exc}")
    finally:
        conn.close()
