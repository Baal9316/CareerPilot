"""Home page — what CareerPilot does and how to start."""

import streamlit as st

st.title("CareerPilot")
st.write("AI-powered job search assistant — MBAX 6418 final project (CU Boulder, Leeds School of Business).")
st.write(
    "CareerPilot helps you find relevant jobs, understand how well you match, and prepare "
    "application materials — with AI that explains its reasoning and leaves the final say to you."
)
st.subheader("How to start")
st.write(
    "1. Upload your resume\n"
    "2. Discover jobs that fit your preferences\n"
    "3. Review match explanations and skill gaps\n"
    "4. Draft tailored resumes and cover letters\n"
    "5. Track your applications"
)
st.caption("Scores and AI drafts are advisory — review before use.")
