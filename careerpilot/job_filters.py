"""Derived job facets and pure filtering for the Jobs page (task 09).

The jobs schema (task 07) stores title, company, location, description,
salary and a remote flag — but no job type, industry or required degree.
Until those become real columns, this module derives them from the posting
text with conservative keyword rules, so the whole filter set works today.
Every function here is pure and Streamlit-free: pass dicts/lists in, get
values back. ``apply_filters`` is the single entry point the page uses; it
never mutates the input jobs.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

JOB_TYPE_LABELS = {
    "full_time": "Full-time",
    "part_time": "Part-time",
    "internship": "Internship",
}

DEGREE_LABELS = {
    "bachelor": "Bachelor's",
    "master": "Master's",
    "mba": "MBA",
    "phd": "PhD",
}

_INTERNSHIP_RE = re.compile(r"\bintern(?:ship)?\b", re.IGNORECASE)
_PART_TIME_RE = re.compile(r"\bpart[- ]time\b", re.IGNORECASE)
_FULL_TIME_RE = re.compile(r"\bfull[- ]time\b", re.IGNORECASE)

#: Industry labels and the keyword patterns that map a posting onto them.
#: The first label whose keyword appears in the title or description wins;
#: a posting can carry several labels (e.g. "Data Analyst, healthcare").
_INDUSTRY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("healthcare", ("healthcare", "health care", "clinical", "hospital", "medical", "pharma", "patient")),
    ("finance", ("finance", "financial", "bank", "lending", "credit", "investment", "insurance", "portfolio")),
    ("technology", ("software", "engineer", "developer", "cloud", "frontend", "backend", "infrastructure", "saas")),
    ("data & analytics", ("analytics", "analyst", "data", "machine learning", "dashboard", "statistics", "sql")),
    ("marketing", ("marketing", "seo", "content", "brand", "campaign", "social media", "growth")),
    ("sales", ("sales", "business development", "account executive", "bdr")),
    ("operations", ("operations", "logistics", "supply chain", "procurement", "vendor")),
    ("customer success", ("customer success", "support", "account manager", "client success")),
    ("people & hr", ("human resources", "recruiting", "talent", "people ops", "hr ") ),
    ("design", ("design", "ux", "ui ", "product designer", "figma")),
)

_BACHELOR_RE = re.compile(
    r"\bbachelor'?s?\b|\bb\.?s\.?\b|\bb\.?a\.?\b|\bundergraduate\b", re.IGNORECASE
)
_MASTER_RE = re.compile(
    r"\bmaster'?s?\b|\bm\.?s\.?\b|\bm\.?a\.?\b|\bgraduate degree\b|\bgrad degree\b",
    re.IGNORECASE,
)
_MBA_RE = re.compile(r"\bmba\b", re.IGNORECASE)
_PHD_RE = re.compile(r"\bph\.?d\.?\b|\bdoctoral\b|\bdoctorate\b", re.IGNORECASE)


def derive_job_type(text: str) -> str:
    """Classify a posting text as internship / part-time / full-time.

    Internships win over part-time (an internship is inherently part-time);
    postings that mention neither default to full-time.
    """
    if _INTERNSHIP_RE.search(text):
        return "internship"
    if _PART_TIME_RE.search(text):
        return "part_time"
    if _FULL_TIME_RE.search(text):
        return "full_time"
    return "full_time"


def derive_industries(title: str, description: str) -> list[str]:
    """Return the industry labels whose keywords appear in the posting."""
    text = f"{title} {description}".casefold()
    matches = []
    for label, keywords in _INDUSTRY_RULES:
        if any(keyword in text for keyword in keywords):
            matches.append(label)
    return matches


def derive_degrees(title: str, description: str) -> list[str]:
    """Return the education levels a posting mentions (may be empty)."""
    text = f"{title} {description}"
    degrees = []
    for regex, label in (
        (_BACHELOR_RE, "bachelor"),
        (_MASTER_RE, "master"),
        (_MBA_RE, "mba"),
        (_PHD_RE, "phd"),
    ):
        if regex.search(text):
            degrees.append(label)
    return degrees


def annotate_job(job: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of *job* with derived ``job_type``, ``industries``, ``degrees``."""
    annotated = dict(job)
    text = f"{job.get('title') or ''} {job.get('description') or ''}"
    annotated["job_type"] = derive_job_type(text)
    annotated["industries"] = derive_industries(job.get("title") or "", job.get("description") or "")
    annotated["degrees"] = derive_degrees(job.get("title") or "", job.get("description") or "")
    return annotated


def _casefold_matches(value: str | None, options: Iterable[str]) -> bool:
    if value is None:
        return False
    folded = value.casefold()
    return any(folded == option.casefold() for option in options)


def facets(jobs: list[dict[str, Any]]) -> dict[str, Any]:
    """Return the option lists and pay range the UI derives from *jobs*.

    Keys: ``locations``, ``employers``, ``industries``, ``degrees``,
    ``job_types`` (all sorted), and ``pay_range`` (``(min, max)`` of the
    posted salaries, or None when no job lists a salary).
    """
    annotated = [annotate_job(job) for job in jobs]
    salaries = [
        value
        for job in jobs
        for value in (job.get("salary_min"), job.get("salary_max"))
        if value is not None
    ]
    return {
        "locations": sorted({job["location"] for job in jobs if job.get("location")}),
        "employers": sorted({job["company"] for job in jobs if job.get("company")}),
        "industries": sorted({label for job in annotated for label in job["industries"]}),
        "degrees": sorted({label for job in annotated for label in job["degrees"]}),
        "job_types": sorted({job["job_type"] for job in annotated}),
        "pay_range": (int(min(salaries)), int(max(salaries))) if salaries else None,
    }


def apply_filters(
    jobs: list[dict[str, Any]],
    *,
    query: str | None = None,
    locations: Iterable[str] | None = None,
    job_types: Iterable[str] | None = None,
    pay_min: int | None = None,
    pay_max: int | None = None,
    arrangements: Iterable[str] | None = None,
    employers: Iterable[str] | None = None,
    industries: Iterable[str] | None = None,
    degrees: Iterable[str] | None = None,
    connected_companies: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """Return the jobs matching every constraint (AND).

    A None or empty option set means "no constraint". ``query`` must match
    every whitespace-separated token against title/company/location/
    description (case-insensitive). ``pay_min``/``pay_max`` filter on salary
    overlap and hide postings that list no salary. ``arrangements`` accepts
    ``'remote'`` and/or ``'onsite'`` (a posting is onsite when not remote).
    ``connected_companies`` keeps only jobs at those companies (the page
    passes None until networking data exists).
    """
    tokens = [token.casefold() for token in (query or "").split()]
    locations = list(locations) if locations else []
    job_types = list(job_types) if job_types else []
    arrangements = list(arrangements) if arrangements else []
    employers = list(employers) if employers else []
    industries = list(industries) if industries else []
    degrees = list(degrees) if degrees else []
    connected = list(connected_companies) if connected_companies else []

    results: list[dict[str, Any]] = []
    for job in jobs:
        annotated = annotate_job(job)
        if tokens:
            haystack = " ".join(
                str(job.get(key) or "") for key in ("title", "company", "location", "description")
            ).casefold()
            if not all(token in haystack for token in tokens):
                continue
        if locations and not _casefold_matches(job.get("location"), locations):
            continue
        if job_types and annotated["job_type"] not in job_types:
            continue
        if arrangements:
            remote = bool(job.get("remote"))
            if "remote" in arrangements and not remote:
                continue
            if "onsite" in arrangements and remote:
                continue
        if employers and not _casefold_matches(job.get("company"), employers):
            continue
        if industries and not any(label in industries for label in annotated["industries"]):
            continue
        if degrees and not any(label in degrees for label in annotated["degrees"]):
            continue
        pay_min = pay_min if pay_min is not None else None
        if pay_min is not None or pay_max is not None:
            salary_min = job.get("salary_min")
            salary_max = job.get("salary_max")
            if salary_min is None or salary_max is None:
                continue
            if pay_min is not None and salary_max < pay_min:
                continue
            if pay_max is not None and salary_min > pay_max:
                continue
        if connected:
            company = job.get("company")
            if company is None or not any(company.casefold() == c.casefold() for c in connected):
                continue
        results.append(job)
    return results


def format_pay(job: dict[str, Any]) -> str:
    """Human label for a job's salary band, or 'Pay not listed'."""
    salary_min, salary_max = job.get("salary_min"), job.get("salary_max")
    if salary_min is None and salary_max is None:
        return "Pay not listed"
    low = f"${int(salary_min):,}" if salary_min is not None else None
    high = f"${int(salary_max):,}" if salary_max is not None else None
    if low and high:
        return f"{low}–{high}"
    return low or high or "Pay not listed"
