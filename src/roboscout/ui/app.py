"""RoboScout AI — Streamlit Dashboard Entrypoint."""

from __future__ import annotations

import streamlit as st

from roboscout.ui.context import get_app_context, render_safety_banner

st.set_page_config(
    page_title="RoboScout AI",
    page_icon="🤖",
    layout="wide",
)

settings, repo = get_app_context()

st.title("RoboScout AI")
st.subheader("Human-in-the-Loop Robotics Career Discovery & Application Assistant")
render_safety_banner(settings)

metrics = repo.get_dashboard_metrics()
c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Active Jobs", metrics["active_jobs"])
c2.metric("Email Roles", metrics["email_jobs"])
c3.metric("Drafts Pending", metrics["drafts_pending"])
c4.metric("Approved", metrics["drafts_approved"])
c5.metric("Dry-Run Sent", metrics["sent_dry"])
c6.metric("Live Sent", metrics["sent_live"])

st.markdown(
    """
### How to use RoboScout AI
1. **Profile & Settings** — Ingest `data/resume.pdf` into your structured candidate profile and check API/OAuth status.
2. **Discover Jobs** — Trigger manual discovery across public Greenhouse, Lever, Ashby boards, and Tavily web search.
3. **Review Queue** — Filter ranked robotics roles across India, Germany, Switzerland, Netherlands, and Singapore; inspect 100-pt match breakdowns, official links, and email source URLs; edit and individually **Approve / Reject / Send** emails.
4. **Application History** — Inspect full audit logs of approvals, invalidations, dry-run sends, and live Gmail sends.

> **Safety guarantees:** Discovery, matching, and drafting are strictly separated from sending. Any edit to recipient, subject, body, or attachment invalidates prior approval. Scheduled daily runs perform discovery ONLY and never send emails.
"""
)
