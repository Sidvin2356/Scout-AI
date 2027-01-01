"""Discover Jobs page — manual discovery trigger & run history."""

from __future__ import annotations

import streamlit as st

from roboscout.graph.workflow import run_discovery_pipeline
from roboscout.ui.context import get_app_context, render_safety_banner

st.set_page_config(page_title="Discover Jobs — RoboScout AI", page_icon="🔎", layout="wide")
settings, repo = get_app_context()

st.title("Discover Jobs")
render_safety_banner(settings)

st.write(
    f"Target countries: `{', '.join(settings.target_country_list)}` | "
    f"Graduation year: `{settings.candidate_grad_year}` | "
    f"Max jobs/run: `{settings.max_jobs_per_run}`"
)

if not settings.tavily_api_key.strip():
    st.info(
        "Tavily API key is not configured yet. Discovery will still query seeded public "
        "Greenhouse/Lever/Ashby boards; add `TAVILY_API_KEY` in `.env` for broad web discovery."
    )

min_draft_score = st.slider(
    "Minimum match score to auto-generate email draft (for published-email roles only)",
    min_value=0,
    max_value=100,
    value=40,
    step=5,
)

if st.button("Run Discovery Pipeline Now", type="primary"):
    with st.spinner("Running LangGraph pipeline (discover -> verify -> match -> draft)..."):
        try:
            summary = run_discovery_pipeline(
                settings=settings,
                repo=repo,
                trigger_source="manual",
                min_score_for_draft=min_draft_score,
            )
            st.success("Discovery run completed (no emails were sent).")
            st.json(summary)
        except Exception as exc:
            st.error(f"Discovery run failed: {exc}")

st.subheader("Recent Discovery Runs")
runs = repo.list_discovery_runs(limit=25)
if runs:
    st.dataframe(runs, use_container_width=True)
else:
    st.caption("No discovery runs recorded yet.")
