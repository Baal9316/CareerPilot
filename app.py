"""CareerPilot — Streamlit entry point and multipage navigation."""

import streamlit as st

from careerpilot.config import load_settings

st.set_page_config(page_title="CareerPilot", layout="wide")


def _render_setup_status() -> None:
    """Render the sidebar setup-status block from config flags only.

    Never shows keys or URLs — only whether each capability is configured.
    """
    settings = load_settings()
    st.sidebar.subheader("Setup status")
    st.sidebar.write("✅ LLM" if settings.llm_configured else "⚠️ LLM")
    st.sidebar.write("✅ Document parser" if settings.ocr_configured else "⚠️ Document parser")
    if settings.adzuna_configured:
        st.sidebar.write("✅ Adzuna API")
    else:
        st.sidebar.write("⚠️ Adzuna API — sample job dataset will be used")
    st.sidebar.caption("Scores and AI drafts are advisory — review before use.")


def main() -> None:
    """Create the multipage app and run the selected page."""
    pages = [
        st.Page("pages/home.py", title="Home"),
        st.Page("pages/resume_analysis.py", title="Resume Analysis"),
        st.Page("pages/job_discovery.py", title="Job Discovery"),
        st.Page("pages/job_matching.py", title="Job Matching"),
        st.Page("pages/application_assistant.py", title="Application Assistant"),
        st.Page("pages/career_chat.py", title="Career Chat"),
        st.Page("pages/application_tracker.py", title="Application Tracker"),
    ]
    selected = st.navigation(pages)
    selected.run()
    _render_setup_status()


if __name__ == "__main__":
    main()
