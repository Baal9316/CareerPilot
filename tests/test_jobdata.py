"""Tests for careerpilot.jobdata — dataset, normalization, dedup and fallback.

Network calls are never made: the Adzuna path is exercised with
``httpx.MockTransport`` and every fetch uses explicit ``Settings`` or a
monkeypatched ``load_settings`` so a developer's own ``.env`` cannot leak
keys or traffic into the test run.
"""

import json

import httpx
import pytest

from careerpilot import jobdata as jd
from careerpilot import repository as repo
from careerpilot.config import Settings
from careerpilot.db import get_connection, init_db

SAMPLE = jd.SAMPLE_JOBS_PATH

ADZUNA_SETTINGS = Settings(
    adzuna_app_id="test-app",
    adzuna_app_key="test-key",
    adzuna_country="us",
)


@pytest.fixture
def conn(tmp_path):
    path = tmp_path / "jobs.db"
    init_db(path)
    connection = get_connection(path)
    yield connection
    connection.close()


@pytest.fixture
def no_api(monkeypatch):
    """Force the non-configured path regardless of any developer .env file."""
    monkeypatch.setattr(jd, "load_settings", lambda *a, **k: Settings())


def _adzuna_payload(external_id="ADZ-1001", title="Data Analyst", location="Remote"):
    return {
        "count": 1,
        "results": [
            {
                "id": external_id,
                "title": title,
                "company": {"display_name": "Example Analytics"},
                "location": {"display_name": location},
                "description": "<p>Build dashboards in <b>SQL</b> and Python.</p>",
                "salary_min": 80000,
                "salary_max": 110000,
                "redirect_url": "https://www.adzuna.com/land/adz-1001",
                "created": "2026-11-05T09:00:00Z",
            }
        ],
    }


# --- curated sample dataset -------------------------------------------------


def test_sample_dataset_is_loaded_and_complete():
    jobs = jd.load_sample_jobs()
    assert len(jobs) == 30
    for job in jobs:
        assert job["source"] == "sample"
        assert job["external_id"]
        assert job["title"]
        assert job["company"]
        assert job["location"]
        assert job["description"]
    external_ids = [job["external_id"] for job in jobs]
    assert len(external_ids) == len(set(external_ids))


def test_sample_dataset_is_varied():
    jobs = jd.load_sample_jobs()
    assert any(job["remote"] for job in jobs)  # remote roles exist
    assert any(not job["remote"] for job in jobs)  # in-person roles exist
    assert len({job["location"] for job in jobs}) >= 5
    assert len({job["title"] for job in jobs}) >= 10
    assert sum(job["salary_min"] is not None for job in jobs) >= 25


def test_normalize_sample_job_maps_fields():
    job = jd.normalize_sample_job(
        {
            "external_id": "sample-999",
            "title": " Data Analyst ",
            "company": "Example Corp",
            "location": "Denver, CO",
            "remote": 1,
            "salary_min": 70000,
            "salary_max": 90000,
        },
    )
    assert job == {
        "source": "sample",
        "external_id": "sample-999",
        "title": "Data Analyst",
        "company": "Example Corp",
        "location": "Denver, CO",
        "description": None,
        "salary_min": 70000.0,
        "salary_max": 90000.0,
        "url": None,
        "posted_at": None,
        "remote": True,
    }


@pytest.mark.parametrize(
    ("remote", "expected"),
    [(True, True), (0, False), ("yes", True), ("FALSE", False), (None, False)],
)
def test_normalize_sample_job_remote_coercion(remote, expected):
    job = jd.normalize_sample_job(
        {"external_id": "x", "title": "T", "remote": remote}
    )
    assert job["remote"] is expected


@pytest.mark.parametrize(
    "bad",
    [
        {"external_id": "", "title": "T"},
        {"external_id": "x", "title": ""},
        "not-an-object",
        {"external_id": "x", "title": "T", "remote": "partly"},
        {"external_id": "x", "title": "T", "salary_min": "lots"},
    ],
)
def test_normalize_sample_job_rejects_bad_entries(bad):
    with pytest.raises(ValueError):
        jd.normalize_sample_job(bad)


def test_load_sample_jobs_rejects_duplicate_external_ids(tmp_path):
    payload = [
        {"external_id": "sample-001", "title": "A"},
        {"external_id": "sample-001", "title": "B"},
    ]
    path = tmp_path / "dupes.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate external_id"):
        jd.load_sample_jobs(path)


def test_load_sample_jobs_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        jd.load_sample_jobs(tmp_path / "nope.json")


# --- Adzuna normalization and fetch -----------------------------------------


def test_normalize_adzuna_job_maps_fields():
    job = jd.normalize_adzuna_job(
        {
            "id": "ADZ-42",
            "title": "Product Analyst",
            "company": {"display_name": "Example Corp"},
            "location": {"display_name": "New York, NY"},
            "description": "<p>Measure <i>everything</i>.</p>",
            "salary_min": 90000,
            "created": "2026-11-01T08:00:00Z",
            "redirect_url": "https://www.adzuna.com/land/adz-42",
        }
    )
    assert job["source"] == "adzuna"
    assert job["external_id"] == "ADZ-42"
    assert job["company"] == "Example Corp"
    assert job["location"] == "New York, NY"
    assert job["description"] == "Measure everything."  # HTML stripped
    assert job["salary_min"] == 90000.0
    assert job["salary_max"] is None
    assert job["posted_at"] == "2026-11-01T08:00:00Z"
    assert job["remote"] is False


def test_normalize_adzuna_job_detects_remote_from_location():
    job = jd.normalize_adzuna_job(
        {
            "id": "ADZ-43",
            "title": "Data Analyst",
            "company": {"display_name": "Example Corp"},
            "location": {"display_name": "Remote"},
        }
    )
    assert job["remote"] is True


def test_fetch_adzuna_jobs_queries_each_target_role_once():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json=_adzuna_payload(
                external_id=f"ADZ-{len(requests)}",
                title=request.url.params.get("what", "Data Analyst"),
                location="Remote",
            ),
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    jobs = jd.fetch_adzuna_jobs(
        ["Data Analyst", "Product Manager"],
        settings=ADZUNA_SETTINGS,
        http_client=client,
    )
    assert [r.url.params["app_id"] for r in requests] == ["test-app", "test-app"]
    assert [r.url.params["app_key"] for r in requests] == ["test-key", "test-key"]
    assert sorted(r.url.params["what"] for r in requests) == ["Data Analyst", "Product Manager"]
    assert [job["external_id"] for job in jobs] == ["ADZ-1", "ADZ-2"]


def test_fetch_adzuna_jobs_with_keyword_searches_once_with_what():
    """A keyword search is one query with ``what`` (not per-role queries)."""
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json=_adzuna_payload(
                external_id=f"ADZ-{len(requests)}",
                title=request.url.params.get("what", "unknown"),
                location="Denver, CO",
            ),
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    jobs = jd.fetch_adzuna_jobs(
        ["Data Analyst"],  # ignored when a keyword is given
        keyword="backend engineer",
        settings=ADZUNA_SETTINGS,
        http_client=client,
    )
    assert len(requests) == 1  # one real search, not one query per role
    assert requests[0].url.params["what"] == "backend engineer"
    assert requests[0].url.params["results_per_page"] == "30"  # one page, more results
    assert jobs[0]["title"] == "backend engineer"


def test_fetch_adzuna_jobs_with_location_adds_where():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json=_adzuna_payload(
                external_id="ADZ-1",
                title=request.url.params.get("what", "x"),
                location=request.url.params.get("where", "x"),
            ),
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    jd.fetch_adzuna_jobs(
        keyword="engineer",
        location="Denver",
        settings=ADZUNA_SETTINGS,
        http_client=client,
    )
    assert requests[0].url.params["where"] == "Denver"


def test_fetch_adzuna_jobs_blank_keyword_falls_back_to_roles():
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_adzuna_payload(external_id=f"ADZ-{len(requests)}"))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    jd.fetch_adzuna_jobs(
        ["Data Analyst", "Product Manager"],
        keyword="   ",
        settings=ADZUNA_SETTINGS,
        http_client=client,
    )
    assert sorted(r.url.params["what"] for r in requests) == ["Data Analyst", "Product Manager"]


def test_fetch_adzuna_jobs_location_only_searches_area_once():
    """A city without a keyword browses that area (where=, single request)."""
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=_adzuna_payload(external_id=f"ADZ-{len(requests)}"))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    jd.fetch_adzuna_jobs(
        keyword=None,
        location="Denver",
        settings=ADZUNA_SETTINGS,
        http_client=client,
    )
    assert len(requests) == 1
    assert requests[0].url.params["where"] == "Denver"
    assert "what" not in requests[0].url.params


def test_fetch_adzuna_jobs_dedupes_across_queries():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_adzuna_payload(external_id="ADZ-SAME"))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    jobs = jd.fetch_adzuna_jobs(
        ["Data Analyst", "Product Manager"],
        settings=ADZUNA_SETTINGS,
        http_client=client,
    )
    assert len(jobs) == 1  # same external_id from both queries collapses


def test_fetch_adzuna_jobs_without_keys_raises():
    with pytest.raises(jd.JobApiError, match="not configured"):
        jd.fetch_adzuna_jobs(settings=Settings())


def test_fetch_adzuna_jobs_http_error_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(jd.JobApiError, match="Adzuna"):
        jd.fetch_adzuna_jobs(settings=ADZUNA_SETTINGS, http_client=client)


# --- storage and dedup ------------------------------------------------------


def test_store_jobs_upserts_without_duplicates(conn):
    jobs = jd.load_sample_jobs()
    assert jd.store_jobs(conn, jobs) == 30
    assert jd.store_jobs(conn, jobs) == 30  # same ids refreshed, not duplicated
    rows = repo.list_jobs(conn)
    assert len(rows) == 30
    first_ids = [row["id"] for row in rows]
    rows_again = repo.list_jobs(conn)
    assert [row["id"] for row in rows_again] == first_ids  # stable ids


def test_store_jobs_round_trips_normalized_fields(conn):
    jobs = jd.load_sample_jobs()
    jd.store_jobs(conn, jobs)
    row = repo.get_job(conn, repo.list_jobs(conn)[0]["id"])
    assert row["source"] == "sample"
    assert row["remote"] in (True, False)
    assert row["salary_min"] is None or row["salary_min"] > 0


# --- fetch_and_store_jobs: sources and fallback -----------------------------


def test_falls_back_to_sample_without_keys(conn, no_api):
    result = jd.fetch_and_store_jobs(conn)
    assert result.source == "sample"
    assert result.notice is not None
    assert "Adzuna" in result.notice
    assert len(result.jobs) == 30
    assert len(repo.list_jobs(conn)) == 30


def test_uses_adzuna_when_keys_present(conn):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_adzuna_payload(external_id="ADZ-LIVE"))

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = jd.fetch_and_store_jobs(
        conn, target_roles=["Data Analyst"], settings=ADZUNA_SETTINGS, http_client=client
    )
    assert result.source == "adzuna"
    assert result.notice is None
    assert [job["external_id"] for job in result.jobs] == ["ADZ-LIVE"]
    stored = repo.list_jobs(conn)
    assert len(stored) == 1
    assert stored[0]["source"] == "adzuna"


def test_api_failure_falls_back_to_sample_with_notice(conn):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = jd.fetch_and_store_jobs(
        conn, settings=ADZUNA_SETTINGS, http_client=client
    )
    assert result.source == "sample"
    assert result.notice is not None
    assert "Adzuna API unavailable" in result.notice
    assert len(repo.list_jobs(conn)) == 30


