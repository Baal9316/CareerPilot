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
from datetime import datetime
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

EXPERIENCE_LABELS = {
    "junior": "Entry / Junior",
    "mid_level": "Mid-level",
    "senior": "Senior",
    "lead": "Lead / Principal",
}

#: Posted-date options: (label, max days). Missing dates are hidden when a
#: window is selected (the filter is strict, like the pay filter).
POSTED_WINDOWS = (("Any time", None), ("Last 7 days", 7), ("Last 30 days", 30))

_MAX_DAYS_SENIOR = 5
_MAX_DAYS_JUNIOR = 2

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
    ("people & hr", ("human resources", "recruiting", "talent", "people ops", "hr ")),
    ("design", ("design", "ux", "ui ", "product designer", "figma")),
    ("education", ("education", "teaching", "teacher", "training", "curriculum", "university")),
    ("legal", ("legal", "law", "attorney", "compliance", "regulatory", "contracts")),
    ("consulting", ("consulting", "strategy", "advisory", "management consultant")),
    ("retail", ("retail", "store", "merchandiser", "e-commerce", "ecommerce", "inventory")),
)

#: The full, stable industry list the Jobs page offers in its filter
#: dropdown (order preserved). A posting's derived labels come from
#: ``_INDUSTRY_RULES``; the OPTIONS never depend on the current dataset.
INDUSTRY_LABELS: tuple[str, ...] = tuple(label for label, _keywords in _INDUSTRY_RULES)

_BACHELOR_RE = re.compile(
    r"\bbachelor'?s?\b|\bb\.?s\.?\b|\bb\.?a\.?\b|\bundergraduate\b", re.IGNORECASE
)
_MASTER_RE = re.compile(
    r"\bmaster'?s?\b|\bm\.?s\.?\b|\bm\.?a\.?\b|\bgraduate degree\b|\bgrad degree\b",
    re.IGNORECASE,
)
_MBA_RE = re.compile(r"\bmba\b", re.IGNORECASE)
_PHD_RE = re.compile(r"\bph\.?d\.?\b|\bdoctoral\b|\bdoctorate\b", re.IGNORECASE)

# --- experience level --------------------------------------------------------

_LEAD_RE = re.compile(r"\blead\b|\bprincipal\b|\bdirector\b|\bhead of\b", re.IGNORECASE)
_SENIOR_RE = re.compile(r"\bsenior\b|\bsr\.?\b|\bstaff\b", re.IGNORECASE)
_JUNIOR_RE = re.compile(
    r"\bjunior\b|\bjr\.?\b|\bentry[- ]level\b|\bentry\b|\bnew grad(?:uate)?\b|"
    r"\brecent grad(?:uate)?\b|\b0[- ]to?[- ]2\b|\b0-2\b|\b1-2\b|\bless than 2\b",
    re.IGNORECASE,
)
_MID_RE = re.compile(r"\bmid[- ]level\b|\bmid\b", re.IGNORECASE)
#: "N+ years", "N-M years" or spelled-out years ("five plus years").
_YEARS_RE = re.compile(
    r"\b(\d{1,2})\s*(?:\+|plus)?\s*(?:years?|yrs?)\b|\b(\d{1,2})[- ](\d{1,2})\s*(?:years?|yrs?)\b",
    re.IGNORECASE,
)
_WORD_YEARS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_WORD_YEARS_RE = re.compile(
    r"\b(" + "|".join(_WORD_YEARS) + r")\s*(?:\+|plus)?\s*(?:years?|yrs?)\b", re.IGNORECASE
)


def derive_experience_level(title: str, description: str) -> str | None:
    """Classify the seniority a posting asks for, or None when unknown.

    Explicit title words win ("Senior", "Principal", "Junior"), then an
    explicit "mid-level", then posted year requirements (5+ → senior,
    3-4 → mid, 0-2 → junior). Postings with no signal return None so the
    filter can treat them as unknown instead of guessing.
    """
    text = f"{title} {description}"
    if _LEAD_RE.search(text):
        return "lead"
    if _SENIOR_RE.search(text):
        return "senior"
    if _JUNIOR_RE.search(text):
        return "junior"
    if _MID_RE.search(text):
        return "mid_level"
    match = _YEARS_RE.search(text) or _WORD_YEARS_RE.search(text)
    if match:
        groups = [g for g in match.groups() if g]
        if len(groups) == 2:  # "N-M years" band
            years = max(int(groups[0]), int(groups[1]))
        else:
            raw = groups[0]
            years = int(raw) if raw.isdigit() else _WORD_YEARS.get(raw.casefold(), 0)
        if years >= _MAX_DAYS_SENIOR:
            return "senior"
        if years >= 3:
            return "mid_level"
        return "junior"
    return None


# --- posted date --------------------------------------------------------------


def days_since_posted(posted_at: str | None) -> int | None:
    """Days between the posting date and today, or None when unparseable.

    Accepts ``YYYY-MM-DD`` date strings and full ISO datetimes.
    """
    if not posted_at:
        return None
    value = str(posted_at).strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone().replace(tzinfo=None)
    return (datetime.now() - parsed).days


def is_posted_within(posted_at: str | None, days: int) -> bool:
    """True when the posting date is at most *days* old (missing dates fail)."""
    age = days_since_posted(posted_at)
    return age is not None and age <= days


# --- target-role pre-filter (task 08) ----------------------------------------


def matches_target_role(job: dict[str, Any], target_roles: Iterable[dict[str, Any]]) -> bool:
    """True when a posting plausibly fits one of the profile's confirmed roles.

    A job matches when its title shares a meaningful word (len > 3) with a
    target-role title, or when one of the posting's derived industry labels
    overlaps a role's industries. Roles come from the profile's
    ``target_roles`` (task 08): dicts with ``title`` and ``industries``.
    """
    job_tokens = {
        token.strip(".,()/&").casefold()
        for token in re.split(r"[\s\-]+", job.get("title") or "")
        if len(token.strip(".,()/&")) > 3
    }
    job_industries = {label.casefold() for label in derive_industries(job.get("title") or "", job.get("description") or "")}
    for role in target_roles:
        role_title = str(role.get("title") or "").strip()
        role_tokens = {
            token.strip(".,()/&").casefold()
            for token in re.split(r"[\s\-]+", role_title)
            if len(token.strip(".,()/&")) > 3
        }
        if job_tokens & role_tokens:
            return True
        role_industries = [str(item).strip().casefold() for item in (role.get("industries") or [])]
        if any(
            label in role_industries or any(role in label or label in role for role in role_industries)
            for label in job_industries
        ):
            return True
    return False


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
    """Return a copy of *job* with derived job_type/industries/degrees/experience."""
    annotated = dict(job)
    title = job.get("title") or ""
    description = job.get("description") or ""
    text = f"{title} {description}"
    annotated["job_type"] = derive_job_type(text)
    annotated["industries"] = derive_industries(title, description)
    annotated["degrees"] = derive_degrees(title, description)
    annotated["experience_level"] = derive_experience_level(title, description)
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
    experience_levels: Iterable[str] | None = None,
    posted_within_days: int | None = None,
    connected_companies: Iterable[str] | None = None,
    target_roles: Iterable[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Return the jobs matching every constraint (AND).

    A None or empty option set means "no constraint". ``query`` must match
    every whitespace-separated token against title/company/location/
    description (case-insensitive). ``pay_min``/``pay_max`` filter on salary
    overlap and hide postings that list no salary. ``arrangements`` accepts
    ``'remote'`` and/or ``'onsite'`` (a posting is onsite when not remote).
    ``experience_levels`` keeps postings whose derived level is in the set
    (postings with no level signal are hidden once active, like pay).
    ``posted_within_days`` keeps postings at most that many days old
    (unparseable dates hidden once active). ``connected_companies`` keeps
    only jobs at those companies (the page passes None until networking
    data exists). ``target_roles`` pre-filters postings to the profile's
    confirmed target roles (task 08).
    """
    tokens = [token.casefold() for token in (query or "").split()]
    locations = list(locations) if locations else []
    job_types = list(job_types) if job_types else []
    arrangements = list(arrangements) if arrangements else []
    employers = list(employers) if employers else []
    industries = list(industries) if industries else []
    degrees = list(degrees) if degrees else []
    experience_levels = list(experience_levels) if experience_levels else []
    connected = list(connected_companies) if connected_companies else []
    roles = list(target_roles) if target_roles else []

    results: list[dict[str, Any]] = []
    for job in jobs:
        if roles and not matches_target_role(job, roles):
            continue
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
        if experience_levels and annotated["experience_level"] not in experience_levels:
            continue
        if (
            posted_within_days is not None
            and not is_posted_within(job.get("posted_at"), posted_within_days)
        ):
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
        # Adzuna often reports one estimated salary as min == max: show it once
        # instead of "$67,550–$67,550".
        return low if low == high else f"{low}–{high}"
    return low or high or "Pay not listed"
