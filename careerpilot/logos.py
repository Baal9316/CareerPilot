"""Company logo resolution for job cards (task 09).

The curated sample set uses fictional companies (``.example`` domains), so
until live postings arrive every card shows a neutral grey briefcase that
reads clearly as a placeholder. The resolver lights up automatically the
moment a posting carries a ``company_logo_url`` or ``company_domain``
(logo URL wins; otherwise the domain's favicon is used).
"""

from __future__ import annotations

import base64
import re
from typing import Any
from urllib.parse import quote

#: Grey briefcase silhouette — the clearly-a-placeholder fallback logo.
_FALLBACK_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#E9ECF1"/>
  <path d="M20 27v-5a6 6 0 0 1 6-6h12a6 6 0 0 1 6 6v5" fill="none"
        stroke="#98A2B3" stroke-width="4" stroke-linecap="round"/>
  <rect x="12" y="27" width="40" height="21" rx="4" fill="#98A2B3"/>
  <rect x="28" y="35" width="8" height="5" rx="1.5" fill="#E9ECF1"/>
</svg>"""

FALLBACK_LOGO = "data:image/svg+xml;base64," + base64.b64encode(
    _FALLBACK_SVG.encode("utf-8")
).decode("ascii")

_DOMAIN_RE = re.compile(r"^[a-z0-9.-]+$")


def company_logo_url(job: dict[str, Any]) -> str:
    """Return the logo URL for a posting, or the briefcase fallback.

    ``company_logo_url`` (explicit) wins over ``company_domain`` (resolved
    through Google's favicon service). Neither present → the fallback.
    """
    explicit = job.get("company_logo_url")
    if explicit:
        return str(explicit)
    domain = str(job.get("company_domain") or job.get("domain") or "").strip().lower()
    if domain and _DOMAIN_RE.match(domain):
        return f"https://www.google.com/s2/favicons?domain={quote(domain)}&sz=128"
    return FALLBACK_LOGO
