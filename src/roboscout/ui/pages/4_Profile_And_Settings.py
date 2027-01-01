"""Profile & Settings page — resume ingestion & non-secret runtime inspection."""

from __future__ import annotations

import streamlit as st

from roboscout.ingestion import build_candidate_profile
from roboscout.ui.context import get_app_context, render_safety_banner

st.set_page_config(page_title="Profile & Settings — RoboScout AI", page_icon="⚙️", layout="wide")
settings, repo = get_app_context()

st.title("Candidate Profile & Settings")
render_safety_banner(settings)

st.subheader("Resume Ingestion (`resume.pdf`)")
resume_path = settings.resolve_path(settings.resume_path)
st.write(f"Configured resume path: `{resume_path}` (exists: `{resume_path.is_file()}`)")

if st.button("Parse / Refresh resume.pdf into Candidate Profile", disabled=not resume_path.is_file()):
    with st.spinner("Extracting factual candidate profile from resume.pdf..."):
        try:
            profile = build_candidate_profile(
                resume_path,
                gemini_api_key=settings.gemini_api_key,
                gemini_model=settings.gemini_model,
                graduation_year=settings.candidate_grad_year,
                target_countries=settings.target_country_list,
            )
            profile_id = repo.save_candidate_profile(profile)
            st.success(f"Saved candidate profile #{profile_id} (resume SHA-256: `{(profile.resume_sha256 or '')[:16]}...`).")
        except Exception as exc:
            st.error(f"Failed to parse resume: {exc}")

latest = repo.get_latest_candidate_profile()
if latest:
    profile_id, profile = latest
    st.caption(f"Active Candidate Profile ID: `#{profile_id}` | Resume SHA-256: `{(profile.resume_sha256 or 'n/a')[:16]}...`")
    st.json(profile.model_dump(exclude={"raw_text_excerpt"}))
else:
    st.info("No candidate profile stored yet. Place your `resume.pdf` at the path above and click Parse.")

st.subheader("Non-Secret Runtime Configuration")
st.json(settings.non_secret_summary())
