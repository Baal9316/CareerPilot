"""Profile page: resume upload, AI profile build (T08) and editable form.

Flow:
1. Upload a resume (PDF/DOCX) — stored as before.
2. Optionally upload a LinkedIn profile PDF or paste its text (never
   scraped; the file is read client-side only).
3. "Build profile with AI" extracts a structured profile from both texts,
   merges them (flagging disagreements), infers 3-5 target roles, stores
   them, and shows an editable form.
4. The user edits the form and confirms/removes/adds target roles, then
   saves — the confirmed profile and roles go back into SQLite.

All LLM calls happen only on the explicit button click; the unconfigured
case surfaces a readable error instead of crashing.
"""

from __future__ import annotations

import sqlite3

import streamlit as st

from careerpilot import parsing, profiling, repository, state
from careerpilot.db import get_connection, init_db
from careerpilot.llm import LlmError, from_settings
from careerpilot.profiling import ProfileBuildError

TITLE = "Profile"
DESCRIPTION = "Upload your resume (and optionally LinkedIn), then build your AI profile."
PREVIEW_LIMIT = 2000
EMPTY_STATE = (
    "No resume uploaded yet — upload a PDF or DOCX and your extracted "
    "profile will appear here."
)


def _upload_key(uploaded) -> str:
    """Stable session key for a resume upload (file_id, falling back to name+size)."""
    file_id = getattr(uploaded, "file_id", None)
    if file_id:
        return f"resume:{file_id}"
    return f"resume:{uploaded.name}:{len(uploaded.getvalue())}"


def _store_upload(uploaded) -> tuple[int, str]:
    """Extract text and persist profile + resume; returns (profile_id, text)."""
    kind = parsing.file_type(uploaded.name)
    if kind is None:
        raise ValueError("Unsupported file type — upload a .pdf or .docx resume.")
    text = parsing.extract_text(uploaded.name, uploaded.getvalue())
    parser = "pymupdf" if kind == "pdf" else "python-docx"
    init_db()  # idempotent; also runs the v1->v2 migration on old databases
    conn = get_connection()
    try:
        profile_id = state.get_current_profile_id()
        if profile_id is None or repository.get_profile(conn, profile_id) is None:
            profile_id = repository.create_profile(conn, raw_resume_text=text)
        else:
            repository.update_profile(conn, profile_id, raw_resume_text=text)
        repository.create_resume(
            conn,
            profile_id=profile_id,
            filename=uploaded.name,
            file_type=kind,
            raw_text=text,
            parser=parser,
        )
    finally:
        conn.close()
    return profile_id, text


def _profile_summary() -> None:
    """Show the loaded profile and upload history when nothing new is pending."""
    profile_id = state.get_current_profile_id()
    if profile_id is None:
        st.info(EMPTY_STATE)
        return
    conn = get_connection()
    try:
        profile = repository.get_profile(conn, profile_id)
        uploads = repository.list_resumes(conn, profile_id=profile_id)
    except sqlite3.OperationalError:  # database not initialized yet in this environment
        profile, uploads = None, []
    finally:
        conn.close()
    if profile is not None:
        count = len(uploads)
        st.success(f"Your saved profile is loaded ({count} resume upload{'s' if count != 1 else ''}).")
        if uploads:
            st.caption(f"Latest upload: {uploads[0]['filename']} ({uploads[0]['parser']})")
    else:
        st.info(EMPTY_STATE)


def _preview(uploaded) -> str:
    """Re-extract text for the preview pane (stateless, no side effects)."""
    try:
        return parsing.extract_text(uploaded.name, uploaded.getvalue())
    except Exception:
        return ""  # corrupt upload — the store path already surfaced the error


# --- T08: profile builder ------------------------------------------------------


def _linkedin_widgets() -> None:
    """Render the optional LinkedIn input (upload PDF or paste text)."""
    st.file_uploader(
        "Optional: LinkedIn profile (PDF)",
        type=["pdf"],
        key="linkedin_file",
        help="CareerPilot never scrapes or fetches LinkedIn — it only reads what you provide.",
    )
    st.text_area(
        "Or paste your LinkedIn profile text:",
        value="",
        key="linkedin_paste",
        help="Paste text from your LinkedIn profile. CareerPilot never scrapes or fetches LinkedIn.",
    )


def _linkedin_from_session() -> str:
    """Read the LinkedIn input widgets from session state (empty when unset)."""
    pasted = st.session_state.get("linkedin_paste") or ""
    if pasted.strip():
        return pasted.strip()
    linkedin = st.session_state.get("linkedin_file")
    if linkedin is not None:
        try:
            if parsing.file_type(linkedin.name):
                return parsing.extract_text(linkedin.name, linkedin.getvalue())
        except Exception:
            st.error("Could not read the LinkedIn PDF — paste the profile text instead.")
    return ""


def _run_build(profile_id: int) -> None:
    """Build the profile with the LLM and store it (draft + persisted)."""
    conn = get_connection()
    progress = None
    try:
        profile = repository.get_profile(conn, profile_id)
        resume_text = (profile or {}).get("raw_resume_text") or ""
        if not resume_text.strip():
            st.error("Your resume has no extractable text yet — upload a different file first.")
            return
        linkedin_text = _linkedin_from_session()
        llm = from_settings()
        progress = st.progress(0.0, text="Starting… building a profile usually takes 1–3 minutes.")

        def on_step(label: str, done: float) -> None:
            progress.progress(done, text=f"{label}…" if done < 1 else "Done")

        built = profiling.build_profile(
            resume_text, llm, linkedin_text=linkedin_text or None, on_step=on_step
        )
    except (LlmError, ProfileBuildError) as exc:
        st.error(str(exc))
        return
    finally:
        if progress is not None:
            progress.empty()  # never leave a half-full bar behind
        conn.close()

    conn = get_connection()
    try:
        repository.update_profile(
            conn,
            profile_id,
            raw_linkedin_text=linkedin_text or None,
            extracted=built.profile.model_dump(),
            target_roles=[role.model_dump() for role in built.target_roles],
        )
    finally:
        conn.close()
    state.set_draft_profile(built.profile.model_dump())
    state.set_draft_roles([role.model_dump() for role in built.target_roles])
    st.success(
        f"Your AI profile is ready — {len(built.target_roles)} target roles inferred. "
        "Review it below and save when you are happy."
    )
    for mismatch in built.mismatches:
        st.warning(mismatch)


def _format_contacts(contacts: dict) -> str:
    return "\n".join(f"{label}: {value}" for label, value in contacts.items())


def _parse_contacts(text: str) -> dict[str, str]:
    contacts: dict[str, str] = {}
    for line in text.splitlines():
        if ":" in line:
            label, value = line.split(":", 1)
            label, value = label.strip(), value.strip()
            if label and value:
                contacts[label] = value
    return contacts


def _education_rows(profile: dict) -> list[dict]:
    return [
        {"school": e.get("school", ""), "degree": e.get("degree", ""), "dates": e.get("dates", "")}
        for e in profile.get("education", [])
    ]


def _experience_rows(profile: dict) -> list[dict]:
    return [
        {
            "employer": e.get("employer", ""),
            "title": e.get("title", ""),
            "dates": e.get("dates", ""),
            "bullets": "\n".join(e.get("bullets", [])),
        }
        for e in profile.get("experience", [])
    ]


def _save_profile(profile_id: int, draft: dict) -> None:
    """Persist the edited form: textual fields, lists, education/experience,
    and the confirmed target roles."""
    st.subheader("Edit your profile")
    with st.form("profile_form"):
        name = st.text_input("Name", value=draft.get("name", ""))
        headline = st.text_input("Headline", value=draft.get("headline", ""))
        summary = st.text_area("Summary", value=draft.get("summary", ""))
        contacts_text = st.text_area(
            "Contacts (one per line, label: value)",
            value=_format_contacts(draft.get("contacts", {})),
        )
        skills_text = st.text_area(
            "Skills (one per line)",
            value="\n".join(draft.get("skills", [])),
        )
        education = st.data_editor(
            _education_rows(draft),
            num_rows="dynamic",
            key="edu_editor",
            column_config={
                "school": st.column_config.TextColumn("School"),
                "degree": st.column_config.TextColumn("Degree"),
                "dates": st.column_config.TextColumn("Dates"),
            },
        )
        experience = st.data_editor(
            _experience_rows(draft),
            num_rows="dynamic",
            key="exp_editor",
            column_config={
                "employer": st.column_config.TextColumn("Employer"),
                "title": st.column_config.TextColumn("Title"),
                "dates": st.column_config.TextColumn("Dates"),
                "bullets": st.column_config.TextColumn("Bullets (one per line)"),
            },
        )
        submitted = st.form_submit_button("Save profile")

    # Handle the save BEFORE the pills widget is created this run: the pill
    # selection then re-initializes from the freshly saved draft, so a role
    # added and saved is selected on the very next save (widget state cannot
    # be written after the widget is instantiated).
    if submitted:
        roles = state.get_draft_roles() or []
        # The pills widget belongs to the previous run at this point, so its
        # selection lives in session state (with the full current list as the
        # fallback for a first-ever submit).
        confirmed_titles = list(
            st.session_state.get("role_pills")
            or [r.get("title", "") for r in roles]
        )
        contacts = _parse_contacts(contacts_text)
        skills = [line.strip() for line in skills_text.splitlines() if line.strip()]
        extra_roles = [st.session_state.pop("pending_role", None) or ""]
        extra_roles = [r for r in extra_roles if r and r not in confirmed_titles]
        all_titles = list(confirmed_titles) + extra_roles
        kept_roles = [r for r in roles if r.get("title") in all_titles]
        for title in all_titles:
            if not any(r.get("title") == title for r in kept_roles):
                kept_roles.append({"title": title, "seniority": "", "industries": [], "evidence": []})
        extracted = {
            "name": name.strip(),
            "headline": headline.strip(),
            "contacts": contacts,
            "summary": summary.strip(),
            "skills": skills,
            "open_to_roles": draft.get("open_to_roles", []),
            "education": [
                {"school": row.get("school", ""), "degree": row.get("degree", ""), "dates": row.get("dates", "")}
                for row in education
            ],
            "experience": [
                {
                    "employer": row.get("employer", ""),
                    "title": row.get("title", ""),
                    "dates": row.get("dates", ""),
                    "bullets": [line.strip() for line in str(row.get("bullets", "")).splitlines() if line.strip()],
                }
                for row in experience
            ],
        }
        conn = get_connection()
        try:
            repository.update_profile(
                conn,
                profile_id,
                name=extracted["name"] or None,
                email=contacts.get("email"),
                extracted=extracted,
                target_roles=kept_roles,
            )
        finally:
            conn.close()
        state.set_draft_profile(extracted)
        state.set_draft_roles(kept_roles)
        st.success("Profile saved.")

    # Roles for the confirmed-role chips. The widget re-initializes from the
    # saved draft: drop any stale selection state, then create it with the
    # full current role list defaulted to selected.
    roles_after = state.get_draft_roles() or []
    role_titles = [r.get("title", "") for r in roles_after if r.get("title")]
    st.session_state.pop("role_pills", None)
    st.pills(
        "Target roles (select the ones to keep; unselect to remove)",
        options=role_titles,
        selection_mode="multi",
        key="role_pills",
        default=role_titles,
    )
    st.text_input("Add a target role", key="new_role")
    if st.button("Add role", key="add_role_btn"):
        st.session_state["pending_role"] = st.session_state.get("new_role", "").strip()
        st.rerun()


def _restore_draft(profile_id: int) -> None:
    """Seed the editable form from a previously saved profile (no LLM call).

    When the app restarts the session is fresh, but the extracted profile
    and confirmed roles are already in SQLite — show them instead of making
    the user rebuild.
    """
    conn = get_connection()
    try:
        profile = repository.get_profile(conn, profile_id)
    except sqlite3.OperationalError:
        profile = None
    finally:
        conn.close()
    if profile and profile.get("extracted"):
        state.set_draft_profile(profile["extracted"])
        state.set_draft_roles(profile.get("target_roles") or [])


def render() -> None:
    """Render the Profile page: uploader, extraction preview and stored state."""
    st.title(TITLE)
    st.caption(DESCRIPTION)

    uploaded = st.file_uploader("Upload your resume (PDF or DOCX)", type=["pdf", "docx"])
    if uploaded is None:
        _profile_summary()
    else:
        key = _upload_key(uploaded)
        if not state.is_resume_upload_processed(key):
            try:
                profile_id, _ = _store_upload(uploaded)
                state.set_current_profile_id(profile_id)
                state.mark_resume_upload_processed(key)
                # A new resume invalidates any previously built profile: clear
                # the draft so the stale data is not restored or edited further.
                state.set_draft_profile(None)
                state.set_draft_roles(None)
                state.mark_draft_stale()
                st.success("Resume stored in your profile.")
            except ValueError as exc:
                st.error(str(exc))
            except Exception as exc:  # corrupt file or storage failure — surface, don't crash
                st.error(f"Could not process the resume: {type(exc).__name__}: {exc}")

        st.subheader("Extracted text")
        preview = _preview(uploaded)
        st.text(preview[:PREVIEW_LIMIT] if preview else "(no text extracted)")
        if not preview:
            st.warning(
                "No extractable text was found — image-based (scanned) PDFs need "
                "OCR, which is planned. The upload was still stored."
            )

    profile_id = state.get_current_profile_id()
    if profile_id is None:
        return

    st.divider()
    st.subheader("AI profile")
    if state.get_draft_profile() is None and not state.is_draft_stale():
        _restore_draft(profile_id)
    draft = state.get_draft_profile()
    if draft is None:
        st.caption(
            "Give the AI your resume text (already on file) and, optionally, "
            "your LinkedIn profile — it builds a structured profile and "
            "infers 3-5 target roles you can confirm or edit."
        )
        _linkedin_widgets()
    else:
        st.caption("Built from your resume and LinkedIn. Edit anything, then save.")
    # The click only records the request (on_click); the build then runs with
    # the button shown disabled, so a second click cannot restart it. If the
    # run is interrupted (e.g. another widget is used), `finally` re-enables it.
    button_slot = st.empty()
    if state.is_profile_build_requested():
        button_slot.button("Building your profile…", key="build_profile_btn_busy", disabled=True)
        try:
            _run_build(profile_id)
        finally:
            state.clear_profile_build()
    button_slot.button(
        "Build profile with AI", key="build_profile_btn", on_click=state.request_profile_build
    )
    # Re-read after the build: a successful build must show the editable
    # form on the very same run, not on the next interaction.
    if state.get_draft_profile() is not None:
        _save_profile(profile_id, state.get_draft_profile())
