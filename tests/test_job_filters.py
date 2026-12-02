"""Unit tests for the job-search filter engine (task 09) — no Streamlit, no DB."""

from datetime import date, timedelta

from careerpilot.job_filters import (
    apply_filters,
    annotate_job,
    days_since_posted,
    derive_degrees,
    derive_experience_level,
    derive_industries,
    derive_job_type,
    facets,
    format_pay,
    is_posted_within,
    matches_target_role,
)

TODAY = date.today()


def _job(**overrides):
    job = {
        "id": 1,
        "title": "Data Analyst",
        "company": "BluePeak Analytics",
        "location": "Denver, CO",
        "description": (
            "Build dashboards, write SQL and partner with product on KPIs. "
            "Bachelor's degree required."
        ),
        "salary_min": 70000.0,
        "salary_max": 95000.0,
        "remote": False,
        "posted_at": (TODAY - timedelta(days=10)).isoformat(),
    }
    job.update(overrides)
    return job


# --- derivation --------------------------------------------------------------


def test_derive_job_type_defaults_to_full_time():
    assert derive_job_type("No work schedule mentioned.") == "full_time"
    assert derive_job_type("Full-time role with benefits") == "full_time"


def test_derive_job_type_part_time_and_internship():
    assert derive_job_type("Part-time analyst, 20h per week") == "part_time"
    assert derive_job_type("Summer internship — 10 weeks") == "internship"
    # An internship wins even when part-time is also mentioned.
    assert derive_job_type("Part-time internship for students") == "internship"


def test_derive_industries_matches_labels_from_text():
    industries = derive_industries("Data Analyst", "Healthcare dashboards for hospitals")
    assert "data & analytics" in industries
    assert "healthcare" in industries
    assert derive_industries("Chef", "Fine dining") == []


def test_derive_degrees_detects_levels():
    text = "Requires a Bachelor's in CS; an MBA or PhD is a plus."
    assert derive_degrees("Senior Manager", text) == ["bachelor", "mba", "phd"]
    assert derive_degrees("Intern", "No degree required") == []


def test_annotate_job_adds_derived_fields():
    annotated = annotate_job(_job())
    assert annotated["job_type"] == "full_time"
    assert "data & analytics" in annotated["industries"]
    assert "bachelor" in annotated["degrees"]
    # The original job dict is not mutated.
    assert "job_type" not in _job()


# --- facets ------------------------------------------------------------------


def test_facets_built_from_posting_values():
    jobs = [
        _job(id=1, company="BluePeak Analytics", location="Denver, CO", salary_min=50000, salary_max=80000),
        _job(id=2, company="Skyline Health", location="Remote (US)", salary_min=90000, salary_max=120000, remote=True),
    ]
    result = facets(jobs)
    assert result["employers"] == ["BluePeak Analytics", "Skyline Health"]
    assert result["locations"] == ["Denver, CO", "Remote (US)"]
    assert result["pay_range"] == (50000, 120000)
    assert "data & analytics" in result["industries"]


def test_facets_pay_range_none_without_salaries():
    assert facets([_job(salary_min=None, salary_max=None)])["pay_range"] is None


# --- filtering ---------------------------------------------------------------


def test_query_matches_all_tokens_anywhere_in_posting():
    jobs = [_job(id=1, title="Data Analyst"), _job(id=2, title="Marketing Manager", company="BluePeak")]
    assert [j["id"] for j in apply_filters(jobs, query="data analyst")] == [1]
    assert [j["id"] for j in apply_filters(jobs, query="bluepeak marketing")] == [2]
    assert apply_filters(jobs, query="data marketing") == []


def test_location_and_employer_filters():
    jobs = [
        _job(id=1, location="Denver, CO", company="BluePeak Analytics"),
        _job(id=2, location="Remote (US)", company="Skyline Health"),
    ]
    assert [j["id"] for j in apply_filters(jobs, locations=["denver, co"])] == [1]
    assert [j["id"] for j in apply_filters(jobs, employers=["skyline health"])] == [2]
    assert apply_filters(jobs, locations=["Austin, TX"]) == []


def test_job_type_and_arrangement_filters():
    part_time = _job(id=1, description="Part-time analyst")
    remote_job = _job(id=2, description="Analyst", remote=True)
    jobs = [part_time, remote_job]
    assert [j["id"] for j in apply_filters(jobs, job_types=["part_time"])] == [1]
    assert [j["id"] for j in apply_filters(jobs, arrangements=["remote"])] == [2]
    assert [j["id"] for j in apply_filters(jobs, arrangements=["onsite"])] == [1]


def test_pay_filter_overlaps_and_hides_jobs_without_salary():
    jobs = [
        _job(id=1, salary_min=70000, salary_max=95000),
        _job(id=2, salary_min=100000, salary_max=130000),
        _job(id=3, salary_min=None, salary_max=None),
    ]
    assert [j["id"] for j in apply_filters(jobs, pay_min=96000)] == [2]  # job 1 tops out at 95k
    assert [j["id"] for j in apply_filters(jobs, pay_max=80000)] == [1]
    assert apply_filters(jobs, pay_min=140000) == []
    # Jobs without a listed salary are hidden once a pay constraint is set.
    assert [j["id"] for j in apply_filters(jobs, pay_min=70000, pay_max=99999)] == [1]


def test_industry_and_degree_filters():
    jobs = [
        _job(id=1, description="Healthcare analyst, Bachelor's required"),
        _job(id=2, description="Finance analyst, MBA preferred"),
    ]
    assert [j["id"] for j in apply_filters(jobs, industries=["healthcare"])] == [1]
    assert [j["id"] for j in apply_filters(jobs, degrees=["mba"])] == [2]
    assert apply_filters(jobs, industries=["marketing"]) == []


def test_connected_companies_filters_and_empty_set_is_noop():
    jobs = [
        _job(id=1, company="BluePeak Analytics"),
        _job(id=2, company="Skyline Health"),
    ]
    assert [j["id"] for j in apply_filters(jobs, connected_companies=["bluepeak analytics"])] == [1]
    # The page passes None/empty until networking data exists: no constraint.
    assert len(apply_filters(jobs, connected_companies=[])) == 2
    assert len(apply_filters(jobs, connected_companies=None)) == 2


def test_filters_combine_with_and():
    jobs = [
        _job(id=1, location="Denver, CO", remote=False, salary_min=70000, salary_max=95000),
        _job(id=2, location="Remote (US)", remote=True, salary_min=70000, salary_max=95000),
    ]
    result = apply_filters(
        jobs,
        locations=["denver, co"],
        arrangements=["onsite"],
        pay_min=60000,
    )
    assert [j["id"] for j in result] == [1]


# --- formatting --------------------------------------------------------------


def test_format_pay():
    assert format_pay(_job(salary_min=70000, salary_max=95000)) == "$70,000–$95,000"
    assert format_pay(_job(salary_min=None, salary_max=120000)) == "$120,000"
    assert format_pay(_job(salary_min=None, salary_max=None)) == "Pay not listed"
    # One estimate reported as min == max (common on Adzuna) shows once.
    assert format_pay(_job(salary_min=67550, salary_max=67550)) == "$67,550"
    assert format_pay(_job(salary_min=67550.4, salary_max=67550.2)) == "$67,550"


# --- experience level --------------------------------------------------------


def test_derive_experience_level_from_title_words():
    assert derive_experience_level("Senior Data Analyst", "SQL and dashboards") == "senior"
    assert derive_experience_level("Principal Engineer", "Systems") == "lead"
    assert derive_experience_level("Junior Analyst", "Excel") == "junior"
    assert derive_experience_level("Data Analyst", "Mid-level role") == "mid_level"


def test_derive_experience_level_from_years():
    assert derive_experience_level("Analyst", "Five plus years of analytics") == "senior"
    assert derive_experience_level("Analyst", "3-5 years of SQL") == "senior"
    assert derive_experience_level("Analyst", "1-2 years of experience") == "junior"
    assert derive_experience_level("Analyst", "No experience required") is None


def test_annotate_job_includes_experience_level():
    assert annotate_job(_job(title="Senior Data Analyst"))["experience_level"] == "senior"
    entry_job = _job(title="Data Analyst", description="Entry-level analyst, recent graduates welcome")
    assert annotate_job(entry_job)["experience_level"] == "junior"


def test_experience_level_filter():
    jobs = [
        _job(id=1, title="Senior Data Analyst"),
        _job(id=2, title="Data Analyst", description="Mid-level, SQL"),
        _job(id=3, title="Data Analyst", description="Dashboards only"),
    ]
    assert [j["id"] for j in apply_filters(jobs, experience_levels=["senior"])] == [1]
    assert [j["id"] for j in apply_filters(jobs, experience_levels=["mid_level"])] == [2]
    # Unknown levels are hidden once the filter is active.
    assert [j["id"] for j in apply_filters(jobs, experience_levels=["junior"])] == []


# --- posted date -------------------------------------------------------------


def test_days_since_posted_and_window():
    recent = (TODAY - timedelta(days=7)).isoformat()
    assert days_since_posted(recent) == 7
    assert is_posted_within(recent, 7) is True
    assert is_posted_within(recent, 6) is False
    assert days_since_posted(None) is None
    assert days_since_posted("not-a-date") is None
    assert is_posted_within(None, 30) is False


def test_posted_filter_only_keeps_recent():
    jobs = [
        _job(id=1, posted_at=(TODAY - timedelta(days=3)).isoformat()),
        _job(id=2, posted_at=(TODAY - timedelta(days=25)).isoformat()),
        _job(id=3, posted_at=None),
    ]
    assert [j["id"] for j in apply_filters(jobs, posted_within_days=7)] == [1]
    assert [j["id"] for j in apply_filters(jobs, posted_within_days=30)] == [1, 2]


# --- target-role pre-filter (task 08) ----------------------------------------


def test_matches_target_role_by_title_token():
    roles = [{"title": "Data Scientist", "industries": ["Technology"]}]
    assert matches_target_role(_job(title="Senior Data Scientist"), roles)
    assert not matches_target_role(_job(title="Marketing Manager"), roles)


def test_matches_target_role_by_industry():
    roles = [{"title": "Analytics Lead", "industries": ["Data & Analytics"]}]
    assert matches_target_role(
        _job(title="Reporting Analyst", description="Dashboards and SQL"), roles
    )
    assert not matches_target_role(_job(title="Barista", description="Coffee"), roles)


def test_target_roles_param_pre_filters():
    jobs = [
        _job(id=1, title="Data Analyst"),
        _job(id=2, title="UX Designer"),
    ]
    roles = [{"title": "Data Analyst", "industries": []}]
    assert [j["id"] for j in apply_filters(jobs, target_roles=roles)] == [1]
    assert len(apply_filters(jobs, target_roles=None)) == 2
