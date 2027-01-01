"""Review Queue page — filter, inspect scores, edit drafts, and individually approve/send."""

from __future__ import annotations

import streamlit as st

from roboscout.ui.components.draft_editor import render_draft_editor
from roboscout.ui.components.filters import render_job_filters
from roboscout.ui.components.job_cards import render_job_summary
from roboscout.ui.context import get_app_context, render_safety_banner

st.set_page_config(page_title="Review Queue — RoboScout AI", page_icon="📬", layout="wide")
settings, repo = get_app_context()

st.title("Review Queue")
render_safety_banner(settings)

filters = render_job_filters()
jobs = repo.list_jobs_with_details(**filters)

st.caption(f"Showing **{len(jobs)}** matching opportunities.")
if not jobs:
    st.info("No opportunities match your current filters. Run discovery or widen your filters.")
    st.stop()

for job in jobs:
    score_tag = f"{job['total_score']}/100" if job.get("total_score") is not None else "—"
    draft_tag = f" | Draft: {job['draft_status']}" if job.get("draft_status") else ""
    expander_title = f"[{score_tag}] {job['title']} — {job['organization_name']} ({job.get('country_code') or '?'}){draft_tag}"
    with st.expander(expander_title, expanded=False):
        render_job_summary(job)
        render_draft_editor(job, settings, repo)
