"""Small helpers for showing data safely in Streamlit markdown.

Streamlit renders text between two ``$`` signs as LaTeX math, so a pay band
like "$80,000–$100,000" turned into a math-font "80, 000–100,000". Pass any
job, resume or AI text through :func:`md_safe` before ``st.markdown`` /
``st.caption``.
"""

from __future__ import annotations

__all__ = ["md_safe"]


def md_safe(text: str) -> str:
    """Escape ``$`` so Streamlit shows it literally instead of starting math mode."""
    return text.replace("\\$", "$").replace("$", "\\$")
