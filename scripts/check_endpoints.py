"""Check reachability of CareerPilot's backend endpoints.

Usage::

    python -m scripts.check_endpoints
    python scripts/check_endpoints.py

Prints one line per endpoint (OK/FAIL, name, latency, model presence).
Exits with code 1 if the LLM (9001) or OCR (9005) endpoint fails,
otherwise 0. Never prints keys or request headers.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow running as ``python scripts/check_endpoints.py``, where sys.path[0]
# is scripts/ rather than the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import time

import httpx

from careerpilot.config import Settings, load_settings

TIMEOUT_SECONDS = 10.0
OPTIONAL_HEALTH_PATHS = ("/health", "/v1/models")


def _collect_model_ids(payload: object) -> set[str]:
    """Extract model ids from a vLLM ``/models`` payload (dict or list)."""
    data = payload.get("data", []) if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        return set()
    return {str(item["id"]) for item in data if isinstance(item, dict) and "id" in item}


def check_model(label: str, base_url: str, model: str, api_key: str) -> bool:
    """GET ``{base_url}/models`` and print ``OK/FAIL name latency model-found?``.

    Returns True when the endpoint responds with HTTP 2xx.
    """
    if not base_url or not api_key:
        print(f"FAIL  {label}  -ms  not configured")
        return False
    started = time.monotonic()
    try:
        response = httpx.get(
            f"{base_url.rstrip('/')}/models",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=TIMEOUT_SECONDS,
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        response.raise_for_status()
        found = model in _collect_model_ids(response.json())
        print(f"OK  {label}({model})  {latency_ms}ms  model-found: {'yes' if found else 'no'}")
        return True
    except (httpx.HTTPError, ValueError) as exc:
        print(f"FAIL  {label}({model})  -ms  {type(exc).__name__}")
        return False


def check_optional(label: str, base_url: str, api_key: str) -> bool:
    """Probe an optional endpoint (embeddings / reranker) over known health paths.

    Returns True when one of the probe paths responds with HTTP 2xx.
    """
    if not base_url:
        print(f"FAIL  {label}  -ms  not configured (OPTIONAL)")
        return False
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    started = time.monotonic()
    for path in OPTIONAL_HEALTH_PATHS:
        try:
            response = httpx.get(f"{base_url.rstrip('/')}{path}", headers=headers, timeout=TIMEOUT_SECONDS)
            latency_ms = int((time.monotonic() - started) * 1000)
            if 200 <= response.status_code < 300:
                print(f"OK  {label}  {latency_ms}ms  (OPTIONAL, {path})")
                return True
        except httpx.HTTPError:
            continue
    latency_ms = int((time.monotonic() - started) * 1000)
    print(f"FAIL  {label}  {latency_ms}ms  (OPTIONAL)")
    return False


def check_adzuna(settings: Settings) -> None:
    """Run one minimal Adzuna search when keys are set; otherwise print SKIPPED."""
    if not settings.adzuna_configured:
        print("SKIPPED  Adzuna (no keys — sample dataset will be used)")
        return
    url = f"https://api.adzuna.com/v1/api/jobs/{settings.adzuna_country}/search/1"
    started = time.monotonic()
    try:
        response = httpx.get(
            url,
            params={
                "app_id": settings.adzuna_app_id,
                "app_key": settings.adzuna_app_key,
                "results_per_page": 1,
            },
            timeout=TIMEOUT_SECONDS,
        )
        latency_ms = int((time.monotonic() - started) * 1000)
        response.raise_for_status()
        print(f"OK  Adzuna ({settings.adzuna_country})  {latency_ms}ms  total-results: {response.json().get('count')}")
    except (httpx.HTTPError, ValueError) as exc:
        print(f"FAIL  Adzuna  -ms  {type(exc).__name__}")


def main() -> int:
    """Run every endpoint check and return the process exit code."""
    settings = load_settings()
    ok = check_model("LLM", settings.llm_base_url, settings.llm_model, settings.llm_api_key)
    ok = check_model("OCR", settings.ocr_base_url, settings.ocr_model, settings.ocr_api_key) and ok
    check_optional("EMBEDDINGS", settings.embed_base_url, settings.embed_api_key)
    check_optional("RERANKER", settings.rerank_base_url, settings.rerank_api_key)
    check_adzuna(settings)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
