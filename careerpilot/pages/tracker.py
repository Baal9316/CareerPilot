"""Tracker page: saved applications, their statuses, notes and dates.

Shows a count per status, lists the profile's tracked jobs (grouped by status
or filtered to one), and lets the user change a status, set the applied date,
edit notes, or stop tracking a job. A "Referral" badge slot is reserved for
the networking data from task 21 and stays empty until that data exists.
"""

from __future__ import annotations

import sqlite3
from datetime import date

import streamlit as st

from careerpilot import repository, state
from careerpilot.db import get_connection, init_db
from careerpilot.repository import APPLICATION_STATUSES
from careerpilot.ui_text import md_safe

TITLE = "Tracker"
DESCRIPTION = "Track saved applications and update their status."
EMPTY_STATE = (
    "No applications tracked yet — save a job from the Jobs or Matches page "
    "to start tracking its status here."
)
NO_PROFILE = "Load a profile on the Profile page to see your tracked applications."
ALL_STATUSES = "All"

STATUS_LABELS = {status: status.capitalize() for status in APPLICATION_STATUSES}


def parse_applied_date(value: str | None) -> date | None:
    """Turn a stored ``applied_at`` (``YYYY-MM-DD`` or a timestamp) into a date."""
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def group_by_status(
    applications: list[dict], status_filter: str = ALL_STATUSES
) -> list[tuple[str, list[dict]]]:
    """Return ``[(status, applications)]`` in pipeline order, skipping empty groups.

    With a single status selected, only that group is returned (possibly empty).
    """
    if status_filter != ALL_STATUSES:
        return [(status_filter, [a for a in applications if a["status"] == status_filter])]
    groups = []
    for status in APPLICATION_STATUSES:
        members = [a for a in applications if a["status"] == status]
        if members:
            groups.append((status, members))
    return groups


def save_changes(
    conn: sqlite3.Connection,
    application: dict,
    *,
    status: str,
    applied_on: date | None,
    notes: str | None,
) -> list[str]:
    """Apply the edits from one application card; return the fields that changed.

    The status changes first, so the first move to "applied" stamps today's
    date unless the user also typed a different date, which then wins.
    Blank notes are stored as NULL.
    """
    changed = []
    if status != application["status"]:
        repository.update_application_status(conn, application["id"], status)
        changed.append("status")
    if applied_on != parse_applied_date(application.get("applied_at")):
        repository.update_application_applied_at(conn, application["id"], applied_on)
        changed.append("applied date")
    notes = (notes or "").strip() or None
    if notes != (application.get("notes") or None):
        repository.update_application_notes(conn, application["id"], notes)
        changed.append("notes")
    return changed


def _status_counts(counts: dict[str, int]) -> None:
    """One metric per status across the top of the page."""
    for column, status in zip(st.columns(len(APPLICATION_STATUSES)), APPLICATION_STATUSES):
        column.metric(STATUS_LABELS[status], counts.get(status, 0))


def _remove_controls(conn: sqlite3.Connection, application: dict) -> None:
    """Two-step remove: the first click asks for confirmation."""
    app_id = application["id"]
    if state.get_pending_removal() == app_id:
        st.warning("Stop tracking this job? Its status, notes and dates will be deleted.")
        confirm, cancel = st.columns(2)
        if confirm.button("Confirm remove", key=f"confirm_remove_{app_id}", type="primary"):
            repository.delete_application(conn, app_id)
            state.set_pending_removal(None)
            st.toast("Removed from tracker.")
            st.rerun()
        if cancel.button("Cancel", key=f"cancel_remove_{app_id}"):
            state.set_pending_removal(None)
            st.rerun()
    elif st.button("Remove", key=f"remove_{app_id}"):
        state.set_pending_removal(app_id)
        st.rerun()


def _application_card(conn: sqlite3.Connection, application: dict, referral: str | None) -> None:
    """Editable card for one tracked job."""
    app_id = application["id"]
    with st.container(border=True):
        heading = application["job_title"]
        if application.get("job_company"):
            heading += f" — {application['job_company']}"
        st.markdown(md_safe(f"**{heading}**"))
        if referral:  # filled by task 21; nothing is shown until referral data exists
            st.badge(f"Referral: {referral}", icon=":material/handshake:")
        with st.form(f"application_{app_id}"):
            status = st.selectbox(
                "Status",
                APPLICATION_STATUSES,
                index=APPLICATION_STATUSES.index(application["status"]),
                format_func=STATUS_LABELS.get,
                key=f"status_{app_id}",
            )
            applied_on = st.date_input(
                "Applied on",
                value=parse_applied_date(application.get("applied_at")),
                format="YYYY-MM-DD",
                key=f"applied_{app_id}",
            )
            notes = st.text_area("Notes", value=application.get("notes") or "", key=f"notes_{app_id}")
            if st.form_submit_button("Save changes"):
                changed = save_changes(conn, application, status=status, applied_on=applied_on, notes=notes)
                if changed:
                    st.toast(f"Saved {', '.join(changed)}.")
                    st.rerun()
        st.caption(f"Last updated {application.get('updated_at') or '—'}")
        _remove_controls(conn, application)


def render() -> None:
    """Render the Tracker page."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    profile_id = state.get_current_profile_id()
    if profile_id is None:
        st.info(NO_PROFILE)
        return

    init_db()  # idempotent; makes sure the tables exist on a fresh install
    conn = get_connection()
    try:
        counts = repository.count_applications_by_status(conn, profile_id=profile_id)
        _status_counts(counts)

        applications = repository.list_applications(conn, profile_id=profile_id)
        if not applications:
            st.info(EMPTY_STATE)
            return

        status_filter = st.selectbox(
            "Show",
            (ALL_STATUSES, *APPLICATION_STATUSES),
            format_func=lambda s: s if s == ALL_STATUSES else STATUS_LABELS[s],
            key="tracker_status_filter",
        )
        referrals = repository.referral_statuses(conn, profile_id=profile_id)
        for status, members in group_by_status(applications, status_filter):
            st.subheader(f"{STATUS_LABELS[status]} ({len(members)})")
            if not members:
                st.caption("Nothing here yet.")
            for application in members:
                _application_card(conn, application, referrals.get(application["job_id"]))
    finally:
        conn.close()
