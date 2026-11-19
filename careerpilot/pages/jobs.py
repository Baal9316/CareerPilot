"""Jobs page: search, filters and the results interface (task 09).

Flow: load/refresh postings through ``jobdata`` (Adzuna when configured,
curated sample set otherwise), derive filter facets, run the filter set,
and render the surviving postings as selectable cards. The selected job is
stored through ``careerpilot.state`` so the Matches page can score it.
"""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import db, repository as repo, state
from careerpilot.job_filters import (
    DEGREE_LABELS,
    JOB_TYPE_LABELS,
    annotate_job,
    apply_filters,
    facets,
    format_pay,
)
from careerpilot.jobdata import fetch_and_store_jobs

TITLE = "Jobs"
DESCRIPTION = "Search and filter job postings."
EMPTY_STATE = "No jobs match those filters — widen the search to see more postings."

_REMOTE_OPTIONS = ("Any", "Remote", "Onsite")


def _load_jobs() -> tuple[list[dict], list[str] | None, list[str] | None]:
    """Refresh and return postings plus the data source notice and target roles."""
    db.init_db()
    conn = db.get_connection()
    try:
        profile_id = state.get_current_profile_id()
        profile = repo.get_profile(conn, profile_id) if profile_id is not None else None
        if profile is None:
            profile = repo.get_latest_profile(conn)
        target_roles = [
            role["title"]
            for role in (profile or {}).get("target_roles") or []
            if role and role.get("title")
        ]
        result = fetch_and_store_jobs(conn, target_roles=target_roles or None)
        return repo.list_jobs(conn), [result.notice] if result.notice else None, target_roles
    finally:
        conn.close()


def _connected_companies() -> set[str]:
    """Companies the user already has a contact at (networking data).

    The contacts table does not exist until the networking task lands, so
    this returns an empty set today — the checkbox stays disabled but the
    filter engine is already wired to light up when the table appears.
    """
    db.init_db()
    conn = db.get_connection()
    try:
        rows = conn.execute("SELECT DISTINCT company FROM contacts WHERE company IS NOT NULL")
        return {str(row["company"]) for row in rows.fetchall()}
    except sqlite3.OperationalError:
        return set()
    finally:
        conn.close()


def _render_results(criteria: dict, jobs: list[dict]) -> None:
    """Render the filtered postings as selectable cards."""
    st.subheader(f"{len(jobs)} job{'s' if len(jobs) != 1 else ''} match your filters")
    for job in jobs:
        with st.container(border=True):
            with st.container():
                col_title, col_actions = st.columns([4, 1], vertical_alignment="center")
                with col_title:
                    st.markdown(f"**{job['title']}**")
                    st.caption(job.get("company") or "—")
                with col_actions:
                    if st.button("Select this job", key=f"select_{job['id']}"):
                        state.set_selected_job(job)
                        st.toast(f"Selected: {job['title']} — open Matches to score it.")
            badge = [JOB_TYPE_LABELS.get(annotate_job(job)["job_type"], "Full-time")]
            badge.append("Remote" if job.get("remote") else "Onsite")
            badge.append(format_pay(job))
            badge.extend(annotate_job(job)["industries"])
            badge.extend(DEGREE_LABELS[d] if d in DEGREE_LABELS else d for d in annotate_job(job)["degrees"])
            st.caption(" · ".join(badge))
            st.markdown(f"📍 {job.get('location') or 'Location not listed'}")
            with st.expander("View description"):
                st.write(job.get("description") or "No description provided.")
                if job.get("url"):
                    st.link_button("Open original posting ↗", job["url"])


def render() -> None:
    """Render the Jobs page: filters, search, then results."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    try:
        jobs, source_notice, target_roles = _load_jobs()
    except Exception as exc:  # noqa: BLE001 — surface any data-layer failure to the user
        st.error(f"Could not load job data: {exc}")
        return

    if source_notice:
        st.caption(f"ℹ️ {source_notice}")
    if target_roles:
        st.caption(f"🎯 Searching for your confirmed target roles: {', '.join(target_roles)}")

    facets_data = facets(jobs)
    connected = _connected_companies()

    with st.form("job_search"):
        query = st.text_input("Search", placeholder="Title, company or keyword…")
        col_a, col_b = st.columns(2)
        with col_a:
            locations = st.multiselect("Location", options=facets_data["locations"], help="Leave empty for any location.")
            employers = st.multiselect("Employer", options=facets_data["employers"])
            job_types = st.multiselect(
                "Job type",
                options=list(JOB_TYPE_LABELS),
                format_func=JOB_TYPE_LABELS.get,
            )
        with col_b:
            industries = st.multiselect("Job function / industry", options=facets_data["industries"])
            degrees = st.multiselect(
                "Degree level (from posting text)",
                options=list(DEGREE_LABELS),
                format_func=DEGREE_LABELS.get,
            )
            arrangements = st.radio("Onsite / remote", options=_REMOTE_OPTIONS, horizontal=True)
        pay_range = facets_data["pay_range"]
        if pay_range is None:
            st.caption("No salary data in this dataset — the pay filter is disabled.")
            pay_min, pay_max = None, None
        else:
            pay_min, pay_max = st.slider(
                "Pay range (annual)",
                min_value=int(pay_range[0] / 10000) * 10000,
                max_value=(int(pay_range[1] / 10000) + 1) * 10000,
                value=(int(pay_range[0] / 10000) * 10000, (int(pay_range[1] / 10000) + 1) * 10000),
                step=10000,
            )
            if pay_min == pay_range[0] and pay_max >= pay_range[1]:
                pay_min, pay_max = None, None
        only_connected = st.checkbox(
            "Only companies where I have a contact",
            value=False,
            disabled=not connected,
            help="Requires contacts on the Networking page."
            if not connected
            else "Show postings from companies in your network.",
        )
        submitted = st.form_submit_button("Search jobs")

    if submitted:
        criteria = {
            "query": query.strip() or None,
            "locations": locations,
            "job_types": job_types,
            "pay_min": pay_min,
            "pay_max": pay_max,
            "arrangements": [arrangements] if arrangements != "Any" else None,
            "employers": employers,
            "industries": industries,
            "degrees": degrees,
            "connected_companies": connected if only_connected else None,
        }
        results = apply_filters(jobs, **criteria)
        state.set_search_results(criteria, results)
    else:
        criteria, results = state.get_search_results()
        if criteria is None:
            criteria = {}

    if results:
        _render_results(criteria, results)
    else:
        st.info(EMPTY_STATE)

    # Rendered after the results so the click handler's set_selected_job has run.
    selected = state.get_selected_job()
    if selected:
        st.info(
            f"📌 Selected: **{selected.get('title')}** at {selected.get('company') or '—'} — "
            "open the Matches page to see how it scores against your profile."
        )
