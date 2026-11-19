"""Unit tests for the company logo resolver (task 09 UI)."""

from careerpilot.logos import FALLBACK_LOGO, company_logo_url


def test_missing_logo_info_returns_fallback():
    assert company_logo_url({"company": "BluePeak Analytics"}) == FALLBACK_LOGO
    assert company_logo_url({}) == FALLBACK_LOGO


def test_company_domain_resolves_to_favicon_url():
    url = company_logo_url({"company": "Skyline Health", "company_domain": "skylinehealth.com"})
    assert url.startswith("https://www.google.com/s2/favicons?domain=")
    assert "skylinehealth.com" in url


def test_explicit_logo_url_wins_over_domain():
    job = {
        "company": "Acme",
        "company_domain": "acme.com",
        "company_logo_url": "https://cdn.acme.com/logo.png",
    }
    assert company_logo_url(job) == "https://cdn.acme.com/logo.png"


def test_invalid_domain_falls_back():
    assert company_logo_url({"company": "Weird", "company_domain": "no_way.invalid!"}) == FALLBACK_LOGO
    assert company_logo_url({"company": "Weird", "domain": "   "}) == FALLBACK_LOGO


def test_fallback_is_an_svg_data_uri():
    assert FALLBACK_LOGO.startswith("data:image/svg+xml;base64,")
