"""Job-data module — one interface, two sources.

``fetch_and_store_jobs`` is the single entry point pages use: it returns a
:class:`JobFetchResult` with normalized postings and a user-facing notice
describing which source was used. Sources behind the same interface:

1. A curated file ``data/sample_jobs.json`` (~30 realistic postings). Always
   available; this is the fallback.
2. The Adzuna jobs API (optional). Used only when ``ADZUNA_APP_ID`` and
   ``ADZUNA_APP_KEY`` are set; if the request fails for any reason the module
   falls back to the sample file and says so in ``notice``.

Normalized postings match the ``jobs`` table (see ``careerpilot/db.py``) and
are stored through :func:`careerpilot.repository.upsert_job`, which keeps
``(source, external_id)`` unique so re-fetching never duplicates rows.

This module never imports Streamlit: the notice is returned so a page (task
09) can render it, and no UI logic lives here. Network calls go through an
injectable ``httpx.Client`` so tests can use ``httpx.MockTransport``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from careerpilot import repository as repo
from careerpilot.config import Settings, load_settings

__all__ = [
    "JobApiError",
    "JobFetchResult",
    "SAMPLE_JOBS_PATH",
    "fetch_adzuna_jobs",
    "fetch_and_store_jobs",
    "load_sample_jobs",
    "normalize_adzuna_job",
    "normalize_sample_job",
    "store_jobs",
]

#: Default location of the curated dataset (resolved from this module's path,
#: so it works regardless of the current working directory).
SAMPLE_JOBS_PATH = Path(__file__).resolve().parents[1] / "data" / "sample_jobs.json"

ADZUNA_API_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/1"
_ADZUNA_TIMEOUT_SECONDS = 15.0
_ADZUNA_MAX_JOBS = 30
_ADZUNA_RESULTS_PER_PAGE = 10

_HTML_TAG_RE = re.compile(r"<[^>]+>")
_WHITESPACE_RE = re.compile(r"\s+")
#: Spaces a stripped tag leaves in front of punctuation ("word ." -> "word.").
_PUNCT_RE = re.compile(r"\s+([.,;:!?])")


class JobApiError(RuntimeError):
    """Raised when an optional job API cannot be used (not configured or failed)."""


@dataclass(frozen=True)
class JobFetchResult:
    """Outcome of one job-data sync.

    ``jobs`` are normalized postings matching the ``jobs`` table. ``source``
    is ``'sample'`` or ``'adzuna'``. ``notice`` is a user-facing message about
    the fallback (None when the primary source succeeded).
    """

    jobs: list[dict[str, Any]]
    source: str
    notice: str | None = None


def _coerce_remote(value: Any) -> bool:
    """Coerce common remote representations (bool, 0/1, strings) to bool."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        if value in (0, 1):
            return bool(value)
        raise ValueError(f"remote must be 0 or 1, got {value!r}")
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "y", "remote"}:
        return True
    if text in {"0", "false", "no", "n", "onsite", "office"}:
        return False
    raise ValueError(f"remote must be a bool, 0/1 or yes/no string, got {value!r}")


def _coerce_salary(value: Any) -> float | None:
    """Return the salary as a float, or None when absent."""
    if value is None or str(value).strip() == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"salary must be numeric, got {value!r}") from exc


def _clean_text(value: Any) -> str | None:
    """Strip HTML tags and collapse whitespace; None when the value is blank."""
    if value is None:
        return None
    text = str(value)
    text = _HTML_TAG_RE.sub(" ", text)
    text = _WHITESPACE_RE.sub(" ", text)
    text = _PUNCT_RE.sub(r"\1", text.strip())
    return text or None


def normalize_sample_job(raw: Any, *, index: int = 0) -> dict[str, Any]:
    """Validate and normalize one entry from the curated sample file.

    Raises ``ValueError`` (with the offending entry's index) when a required
    field is missing or a value cannot be coerced. ``index`` is the entry's
    position in the file, used only to make errors actionable.
    """
    if not isinstance(raw, dict):
        raise ValueError(f"sample_jobs.json entry #{index} is not an object")
    source = raw.get("source", "sample")
    if source != "sample":
        raise ValueError(f"sample_jobs.json entry #{index} has source {source!r}, expected 'sample'")
    external_id = str(raw.get("external_id") or "").strip()
    title = str(raw.get("title") or "").strip()
    if not external_id or not title:
        raise ValueError(
            f"sample_jobs.json entry #{index} is missing external_id or title"
        )
    return {
        "source": "sample",
        "external_id": external_id,
        "title": title,
        "company": _clean_text(raw.get("company")),
        "location": _clean_text(raw.get("location")),
        "description": _clean_text(raw.get("description")),
        "salary_min": _coerce_salary(raw.get("salary_min")),
        "salary_max": _coerce_salary(raw.get("salary_max")),
        "url": str(raw.get("url") or "") or None,
        "posted_at": str(raw.get("posted_at") or "") or None,
        "remote": _coerce_remote(raw.get("remote")),
    }


def load_sample_jobs(path: str | Path | None = None) -> list[dict[str, Any]]:
    """Read and normalize the curated sample dataset.

    *path* defaults to :data:`SAMPLE_JOBS_PATH`. Raises ``FileNotFoundError``
    when the file is missing and ``ValueError`` for malformed content or
    duplicate ``external_id`` values (which would silently collide in the
    ``jobs`` table's unique constraint).
    """
    path = Path(path) if path is not None else SAMPLE_JOBS_PATH
    if not path.is_file():
        raise FileNotFoundError(f"Sample job file not found: {path}")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Sample job file is not valid JSON: {path}") from exc
    if not isinstance(payload, list):
        raise ValueError(f"Sample job file must contain a JSON list of postings: {path}")
    if not payload:
        raise ValueError(f"Sample job file contains no postings: {path}")
    jobs = [normalize_sample_job(entry, index=index) for index, entry in enumerate(payload)]
    seen: set[str] = set()
    for job in jobs:
        external_id = job["external_id"]
        if external_id in seen:
            raise ValueError(f"Duplicate external_id in sample job file: {external_id}")
        seen.add(external_id)
    return jobs


def normalize_adzuna_job(raw: Any) -> dict[str, Any]:
    """Map one Adzuna API result into the normalized posting shape.

    Adzuna nests company and location under ``company.display_name`` and
    ``location.display_name`` and returns ``description`` as HTML, so both
    are flattened and cleaned here. ``remote`` is inferred from the title or
    location mentioning ``remote`` (Adzuna has no reliable remote flag).
    Raises ``ValueError`` for an entry without an id or title.
    """
    if not isinstance(raw, dict):
        raise ValueError("Adzuna result is not an object")
    external_id = str(raw.get("id") or "").strip()
    title = str(raw.get("title") or "").strip()
    if not external_id or not title:
        raise ValueError(f"Adzuna result is missing id or title: {raw!r}")
    company = raw.get("company") or {}
    location = raw.get("location") or {}
    location_name = _clean_text(location.get("display_name")) if isinstance(location, dict) else None
    remote_hint = f"{title} {location_name or ''}".lower()
    return {
        "source": "adzuna",
        "external_id": external_id,
        "title": title,
        "company": _clean_text(company.get("display_name")) if isinstance(company, dict) else None,
        "location": location_name,
        "description": _clean_text(raw.get("description")),
        "salary_min": _coerce_salary(raw.get("salary_min")),
        "salary_max": _coerce_salary(raw.get("salary_max")),
        "url": str(raw.get("redirect_url") or "") or None,
        "posted_at": str(raw.get("created") or "") or None,
        "remote": "remote" in remote_hint,
    }


def fetch_adzuna_jobs(
    target_roles: list[str] | None = None,
    *,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
    max_jobs: int = _ADZUNA_MAX_JOBS,
    results_per_page: int = _ADZUNA_RESULTS_PER_PAGE,
    keyword: str | None = None,
    location: str | None = None,
) -> list[dict[str, Any]]:
    """Query the Adzuna API and return normalized postings.

    With *keyword* the API is searched directly (one query with ``what``,
    plus ``where`` when *location* is given) — a real search of Adzuna's
    index instead of filtering whatever was fetched before. Without it,
    runs one query per confirmed target role (each role as its own
    ``what`` term), dedupes identical ``external_id`` values across
    queries and caps the total at *max_jobs*. Raises :class:`JobApiError`
    when the API keys are missing or any request fails — callers are
    expected to fall back to :func:`load_sample_jobs`. Pass
    *http_client* (e.g. one with ``httpx.MockTransport``) to avoid real
    network calls.
    """
    settings = settings or load_settings()
    if not settings.adzuna_configured:
        raise JobApiError("Adzuna API keys are not configured")
    keyword = (keyword or "").strip()
    if keyword:
        # A real search: one query for the keyword, paginated in a single
        # request (Adzuna allows up to 50 results per page).
        queries = [keyword]
        per_request = min(max_jobs, 50)
    elif location and location.strip():
        # Browse an area: one query scoped by ``where`` only.
        queries = [None]
        per_request = min(max_jobs, 50)
    else:
        queries = [role.strip() for role in (target_roles or []) if role and role.strip()] or [None]
        per_request = results_per_page
    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=_ADZUNA_TIMEOUT_SECONDS)
    jobs: list[dict[str, Any]] = []
    seen: set[str] = set()
    try:
        for query in queries:
            params: dict[str, str | int] = {
                "app_id": settings.adzuna_app_id,
                "app_key": settings.adzuna_app_key,
                "results_per_page": per_request,
            }
            if query is not None:
                params["what"] = query
            if location and location.strip():
                params["where"] = location.strip()
            url = ADZUNA_API_URL.format(country=settings.adzuna_country)
            try:
                response = client.get(url, params=params)
                response.raise_for_status()
                payload = response.json()
            except (httpx.HTTPError, ValueError) as exc:
                raise JobApiError(f"Adzuna request failed: {exc}") from exc
            for entry in payload.get("results", []) if isinstance(payload, dict) else []:
                try:
                    job = normalize_adzuna_job(entry)
                except ValueError as exc:
                    raise JobApiError(f"Adzuna returned an unparseable posting: {exc}") from exc
                if job["external_id"] in seen:
                    continue
                seen.add(job["external_id"])
                jobs.append(job)
                if len(jobs) >= max_jobs:
                    break
            if len(jobs) >= max_jobs:
                break
        return jobs
    finally:
        if owns_client:
            client.close()


def store_jobs(conn: Any, jobs: list[dict[str, Any]]) -> int:
    """Upsert normalized postings into the ``jobs`` table and return the count.

    ``(source, external_id)`` is unique in the table, so re-syncing refreshes
    existing rows in place (stable ids) instead of duplicating them.
    """
    fetched_at = datetime.now(timezone.utc).isoformat()
    for job in jobs:
        repo.upsert_job(
            conn,
            source=job["source"],
            external_id=job["external_id"],
            title=job["title"],
            remote=job["remote"],
            company=job.get("company"),
            location=job.get("location"),
            description=job.get("description"),
            salary_min=job.get("salary_min"),
            salary_max=job.get("salary_max"),
            url=job.get("url"),
            posted_at=job.get("posted_at"),
            fetched_at=fetched_at,
        )
    return len(jobs)


def fetch_and_store_jobs(
    conn: Any,
    *,
    target_roles: list[str] | None = None,
    keyword: str | None = None,
    location: str | None = None,
    settings: Settings | None = None,
    sample_path: str | Path | None = None,
    http_client: httpx.Client | None = None,
) -> JobFetchResult:
    """Fetch jobs from the best available source, store them, and report.

    Uses Adzuna when its keys are configured; on any API failure (or missing
    keys) it falls back to the curated sample file. *keyword*/*location*
    search Adzuna directly (see :func:`fetch_adzuna_jobs`) and are passed
    through verbatim. The result's ``notice`` explains the fallback so a
    page can show it to the user. Returns the stored, normalized postings.
    """
    settings = settings or load_settings()
    if settings.adzuna_configured:
        try:
            jobs = fetch_adzuna_jobs(
                target_roles=target_roles,
                keyword=keyword,
                location=location,
                settings=settings,
                http_client=http_client,
            )
            store_jobs(conn, jobs)
            return JobFetchResult(jobs=jobs, source="adzuna")
        except JobApiError as exc:
            notice = f"Adzuna API unavailable ({exc}) — showing curated sample jobs instead."
    else:
        notice = "No Adzuna API key configured — showing curated sample jobs."
    jobs = load_sample_jobs(sample_path)
    store_jobs(conn, jobs)
    return JobFetchResult(jobs=jobs, source="sample", notice=notice)
