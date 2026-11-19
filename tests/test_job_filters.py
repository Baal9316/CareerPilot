"""Unit tests for the job-search filter engine (task 09) — no Streamlit, no DB."""

from careerpilot.job_filters import (
    apply_filters,
    annotate_job,
    derive_degrees,
    derive_industries,
    derive_job_type,
    facets,
    format_pay,
)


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
