"""Jobs page: search, filters and the results interface (task 09).

Flow: load/refresh postings through ``jobdata`` (Adzuna when configured,
curated sample set otherwise), pre-filter to the profile's confirmed target
roles (task 08, toggleable), run the filter set, and render the surviving
postings as cards. Each card offers a detail view, a "Select this job"
(session state, feeds Matches) and a "Save job" button that creates an
application with status ``saved`` through ``repository`` (task 05). Filters
and results persist in session state so they survive page switches.
"""

from __future__ import annotations

import sqlite3
from urllib.parse import urlencode, urlparse

import streamlit as st

from careerpilot import db, repository as repo, state
from careerpilot.job_filters import (
    DEGREE_LABELS,
    EXPERIENCE_LABELS,
    INDUSTRY_LABELS,
    JOB_TYPE_LABELS,
    POSTED_WINDOWS,
    annotate_job,
    apply_filters,
    days_since_posted,
    facets,
    format_pay,
)
from careerpilot.jobdata import fetch_and_store_jobs
from careerpilot.logos import company_logo_url
from careerpilot.ui_text import md_safe

TITLE = "Jobs"
DESCRIPTION = "Search and filter job postings."
EMPTY_STATE = "No jobs match those filters — widen the search to see more postings."

_REMOTE_OPTIONS = ("Any", "Remote", "Onsite")

#: Reserved top-level domains (RFC 2606) used by the fictional sample postings;
#: links to them never open.
_RESERVED_TLDS = (".example", ".test", ".invalid", ".localhost")
SAMPLE_LINK_NOTE = "Sample posting — this fictional company has no original listing."
SIMILAR_JOBS_BASE = "https://www.linkedin.com/jobs/search/"


def has_real_posting_url(job: dict) -> bool:
    """True when the job links to a real, openable listing (live Adzuna jobs).

    Sample postings are fictional and their URLs use reserved domains such as
    ``careers.bluepeak.example``, which never resolve.
    """
    url = job.get("url") or ""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return (
        job.get("source") != "sample"
        and parsed.scheme in ("http", "https")
        and bool(host)
        and not host.endswith(_RESERVED_TLDS)
    )


def similar_jobs_search_url(job: dict) -> str:
    """A real job-board search for the same title and location."""
    params = {"keywords": job.get("title") or ""}
    location = (job.get("location") or "").strip()
    if location and location.lower() != "remote":
        params["location"] = location
    return f"{SIMILAR_JOBS_BASE}?{urlencode(params)}"


def _rows_for(fresh_jobs: list[dict], conn: sqlite3.Connection) -> list[dict]:
    """Map freshly-fetched postings to their stored rows (which carry ids).

    ``fetch_*`` returns normalized postings keyed by ``external_id``; the
    page renders rows from the ``jobs`` table (``id``, ``title``, ...).
    Only the just-fetched set is returned so results never accumulate
    postings from older searches.
    """
    rows = {row["external_id"]: row for row in repo.list_jobs(conn)}
    return [rows[job["external_id"]] for job in fresh_jobs if job["external_id"] in rows]


def _load_jobs(
    conn: sqlite3.Connection, *, keyword: str | None = None, location: str | None = None
) -> tuple[list[dict], str, str | None, list[dict]]:
    """Refresh postings and return them plus source, notice and target roles.

    ``notice`` is the job-data module's fallback notice (or None when the
    primary source succeeded) — surfaced to the user so a live-API failure
    explains itself instead of silently falling back. When the user has an
    active keyword/location search, those terms are pushed into the Adzuna
    query so the page performs a real search instead of filtering a fixed set.
    """
    profile_id = state.get_current_profile_id()
    profile = repo.get_profile(conn, profile_id) if profile_id is not None else None
    if profile is None:
        profile = repo.get_latest_profile(conn)
    roles = [role for role in (profile or {}).get("target_roles") or [] if role and role.get("title")]
    result = fetch_and_store_jobs(
        conn,
        target_roles=[role["title"] for role in roles] or None,
        keyword=keyword,
        location=location,
    )
    return _rows_for(result.jobs, conn), result.source, result.notice, roles


def _connected_companies(conn: sqlite3.Connection) -> set[str]:
    """Companies the user already has a contact at (networking data).

    The contacts table does not exist until the networking task lands, so
    this returns an empty set today — the checkbox stays disabled but the
    filter engine is already wired to light up when the table appears.
    """
    try:
        rows = conn.execute("SELECT DISTINCT company FROM contacts WHERE company IS NOT NULL")
        return {str(row["company"]) for row in rows.fetchall()}
    except sqlite3.OperationalError:
        return set()


def _posted_label(job: dict) -> str:
    """Human label for when a posting went live."""
    days = days_since_posted(job.get("posted_at"))
    if days is None:
        return job.get("posted_at") or "Date not listed"
    if days == 0:
        return "Posted today"
    if days == 1:
        return "Posted yesterday"
    return f"Posted {days} days ago"


def _render_results(
    conn: sqlite3.Connection,
    profile_id: int | None,
    saved_ids: set[int],
    jobs: list[dict],
) -> None:
    """Render the filtered postings as cards with detail + save/select actions."""
    st.subheader(f"{len(jobs)} job{'s' if len(jobs) != 1 else ''} match your filters")
    for job in jobs:
        annotated = annotate_job(job)
        is_saved = job["id"] in saved_ids
        with st.container(border=True):
            col_logo, col_title, col_actions = st.columns([0.55, 3.0, 1.2], vertical_alignment="center")
            with col_logo:
                st.image(company_logo_url(job), width=40)
            with col_title:
                st.markdown(f"**{md_safe(job['title'])}**")
                st.caption(md_safe(job.get("company") or "—"))
            with col_actions:
                if st.button("✓ Saved" if is_saved else "Save job", key=f"save_{job['id']}", disabled=is_saved):
                    if profile_id is None:
                        st.toast("Create your profile first (Profile page) before saving jobs.")
                    else:
                        try:
                            repo.create_application(
                                conn, profile_id=profile_id, job_id=job["id"], status="saved"
                            )
                            saved_ids.add(job["id"])
                            st.toast(f"Saved “{job['title']}” — track it on the Tracker page.")
                        except sqlite3.IntegrityError:
                            st.toast("Already saved — it's on your Tracker.")
                st.button(
                    "Select this job",
                    key=f"select_{job['id']}",
                    help="Sets the job for the Matches page.",
                    on_click=state.set_selected_job,
                    args=(job,),
                )
            description = job.get("description") or ""
            if description:
                snippet = description if len(description) <= 180 else f"{description[:180].rstrip()}…"
                st.markdown(md_safe(snippet))
            else:
                st.caption("No description provided.")
            badges = [JOB_TYPE_LABELS.get(annotated["job_type"], "Full-time")]
            badges.append("Remote" if job.get("remote") else "Onsite")
            badges.append(format_pay(job))
            if annotated["experience_level"]:
                level = annotated["experience_level"]
                badges.append(EXPERIENCE_LABELS[level] if level in EXPERIENCE_LABELS else level)
            badges.extend(annotated["industries"])
            badges.extend(DEGREE_LABELS[d] if d in DEGREE_LABELS else d for d in annotated["degrees"])
            st.caption(md_safe(" · ".join(badges)))
            st.caption(md_safe(f"📍 {job.get('location') or 'Location not listed'} · 🗓 {_posted_label(job)}"))
            with st.expander("Full description & details"):
                st.markdown(md_safe(job.get("description") or "No description provided."))
                if has_real_posting_url(job):
                    st.link_button("Open original posting ↗", job["url"])
                else:
                    st.caption(SAMPLE_LINK_NOTE)
                    st.link_button(
                        "Find similar real jobs ↗",
                        similar_jobs_search_url(job),
                        help="Searches LinkedIn Jobs for this title and location.",
                    )


def render() -> None:
    """Render the Jobs page: filters, search, then results."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    db.init_db()
    conn = db.get_connection()
    try:
        prior, _ = state.get_search_results()
        prior = prior or {}
        # An active keyword search keeps driving the Adzuna query, so the
        # facets, filters and results all describe the searched set.
        active_query = (prior.get("query") or "").strip() or None
        active_location = (prior.get("location") or "").strip() or None
        jobs, source, notice, target_roles = _load_jobs(
            conn, keyword=active_query, location=active_location
        )
        profile_id = state.get_current_profile_id()
        if profile_id is None:
            latest = repo.get_latest_profile(conn)
            profile_id = latest["id"] if latest else None
        saved_ids = (
            {app["job_id"] for app in repo.list_applications(conn, profile_id=profile_id)}
            if profile_id is not None
            else set()
        )
    except Exception as exc:  # noqa: BLE001 — surface any data-layer failure to the user
        conn.close()
        st.error(f"Could not load job data: {exc}")
        return

    if notice:
        # The module's real fallback notice — e.g. "Adzuna API unavailable (…)
        # — showing curated sample jobs instead." Never hide why a fallback
        # happened from the user.
        st.info(notice)
    elif source == "sample":
        st.info(
            "ℹ️ Showing **curated sample postings** (fictional companies). "
            "Live jobs from real companies with real postings will appear here "
            "once the Adzuna API key is configured."
        )
    else:
        st.caption("Live job postings via the Adzuna API.")

    facets_data = facets(jobs)
    connected = _connected_companies(conn)
    prior, _ = state.get_search_results()
    prior = prior or {}

    with st.form("job_search"):
        query = st.text_input(
            "Search", placeholder="Title, company or keyword…", value=prior.get("query") or ""
        )
        col_a, col_b = st.columns(2)
        with col_a:
            custom_city_option = "✏️ Type a different city…"
            known_cities = sorted(
                {loc for loc in facets_data["locations"] if loc and loc.lower() != "remote"}
            )
            prior_loc = (prior.get("location") or "").strip()
            city_options = ["Anywhere"] + known_cities + [custom_city_option]
            if prior_loc and prior_loc in city_options:
                default_idx = city_options.index(prior_loc)
            elif prior_loc and prior_loc != "Anywhere":
                default_idx = city_options.index(custom_city_option)
            else:
                default_idx = 0
            city_choice = st.selectbox(
                "City, state or zipcode",
                options=city_options,
                index=default_idx,
                placeholder="Type a city…",
                help="Pick a city from the current results, or choose “Type a different city…” to search anywhere.",
            )
            if city_choice == custom_city_option:
                location = st.text_input(
                    "Enter city, state or zipcode",
                    value=prior_loc,
                    placeholder="e.g. Denver, CO — searches Adzuna live",
                ).strip() or None
            else:
                location = None if city_choice == "Anywhere" else city_choice
            job_types = st.multiselect(
                "Job type",
                options=list(JOB_TYPE_LABELS),
                format_func=JOB_TYPE_LABELS.get,
                default=prior.get("job_types") or [],
            )
        with col_b:
            industries = st.multiselect(
                "Job function / industry",
                options=list(INDUSTRY_LABELS),
                format_func=lambda label: label.title(),
                default=prior.get("industries") or [],
                help="A fixed list of functions — filtered against what each posting mentions.",
            )
        prior_arrangement = prior.get("arrangements")
        arrangement_index = 0 if not prior_arrangement else (1 if "remote" in prior_arrangement else 2)
        arrangements = st.radio(
            "Onsite / remote",
            options=_REMOTE_OPTIONS,
            horizontal=True,
            index=arrangement_index,
        )
        pay_range = facets_data["pay_range"]
        if pay_range is None:
            st.caption("No salary data in this dataset — the pay filter is disabled.")
            pay_min, pay_max = None, None
        else:
            low = int(pay_range[0] / 10000) * 10000
            high = (int(pay_range[1] / 10000) + 1) * 10000
            default_low = max(prior.get("pay_min") or low, low)
            default_high = min(prior.get("pay_max") or high, high)
            if default_high < default_low:
                default_low, default_high = low, high
            pay_min, pay_max = st.slider(
                "Pay range (annual)",
                min_value=low,
                max_value=high,
                value=(default_low, default_high),
                step=10000,
                format="$%,d",  # "$60,000" instead of a bare 60000
            )
            if pay_min <= low and pay_max >= high:
                pay_min, pay_max = None, None
        posted_labels = [label for label, _days in POSTED_WINDOWS]
        prior_posted = prior.get("posted_within_days")
        posted_index = 0 if prior_posted is None else (1 if prior_posted == 7 else 2)
        posted_choice = st.selectbox("Posted", options=posted_labels, index=posted_index)
        posted_within_days = dict(POSTED_WINDOWS)[posted_choice]
        only_target_roles = st.checkbox(
            "Only my confirmed target roles",
            value=prior.get("target_roles_on", bool(target_roles)),
            disabled=not target_roles,
            help=(
                "Pre-filters postings to the roles confirmed on the Profile page."
                if target_roles
                else "Confirm target roles on the Profile page to pre-filter jobs."
            ),
        )
        only_connected = st.checkbox(
            "Only companies where I have a contact",
            value=bool(prior.get("connected_companies")),
            disabled=not connected,
            help="Requires contacts on the Networking page."
            if not connected
            else "Show postings from companies in your network.",
        )
        submitted = st.form_submit_button("Search jobs")

    if submitted:
        criteria = {
            "query": query.strip() or None,
            "location": location,
            "job_types": job_types,
            "pay_min": pay_min,
            "pay_max": pay_max,
            "arrangements": [arrangements] if arrangements != "Any" else None,
            "industries": industries,
            "posted_within_days": posted_within_days,
            "connected_companies": connected if only_connected else None,
            "target_roles_on": only_target_roles if target_roles else False,
        }
        search_pool = jobs
        if query.strip() or (location or "").strip():
            # A real search: push the keyword and/or city into the Adzuna
            # query so the filters run over postings that actually match
            # the terms, not over a pre-fetched set that happens not to
            # contain any.
            try:
                result = fetch_and_store_jobs(
                    conn,
                    keyword=query.strip() or None,
                    location=(location or "").strip() or None,
                )
                search_pool = _rows_for(result.jobs, conn)
                if result.notice:
                    st.info(result.notice)
            except Exception as exc:  # noqa: BLE001 — keep the previous set on failure
                st.error(f"Search failed ({exc}) — showing the previous results.")
        results = apply_filters(
            search_pool,
            **{
                key: value
                for key, value in criteria.items()
                if key not in ("target_roles_on", "location")  # location = API where=, not client-side
            },
            target_roles=target_roles if criteria["target_roles_on"] else None,
        )
        state.set_search_results(criteria, results)
    else:
        criteria, results = state.get_search_results()
        if criteria is None:
            # First visit: show every posting (pre-filtered to confirmed target
            # roles when there are any) instead of an empty "no matches" state.
            criteria = {"target_roles_on": bool(target_roles)}
            results = apply_filters(jobs, target_roles=target_roles or None)

    if target_roles:
        on = criteria.get("target_roles_on", bool(target_roles))
        if on:
            roles_text = ", ".join(role["title"] for role in target_roles)
            st.caption(f"🎯 Pre-filtered to your confirmed target roles: {roles_text}")
        else:
            st.caption("Showing all jobs — target-role pre-filter is off.")
    else:
        st.caption("ℹ️ No confirmed target roles yet — upload a resume on the Profile page to pre-filter jobs.")

    if results:
        _render_results(conn, profile_id, saved_ids, results)
    else:
        st.info(EMPTY_STATE)

    # Rendered after the results so the click handler's set_selected_job has run.
    selected = state.get_selected_job()
    if selected:
        st.info(
            f"📌 Selected: **{selected.get('title')}** at {selected.get('company') or '—'} — "
            "open the Matches page to see how it scores against your profile."
        )
    conn.close()
