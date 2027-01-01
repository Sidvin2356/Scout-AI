"""Application History page — immutable audit log & send attempts."""

from __future__ import annotations

import streamlit as st

from roboscout.ui.context import get_app_context, render_safety_banner

st.set_page_config(page_title="Application History — RoboScout AI", page_icon="🗂️", layout="wide")
settings, repo = get_app_context()

st.title("Application History & Audit Log")
render_safety_banner(settings)

tab_sends, tab_events = st.tabs(["Send Attempts", "Approval & Draft Events"])

with tab_sends:
    attempts = repo.list_send_attempts(limit=200)
    if attempts:
        st.dataframe(attempts, use_container_width=True)
    else:
        st.caption("No dry-run or live send attempts yet.")

with tab_events:
    events = repo.list_history(limit=300)
    if events:
        st.dataframe(events, use_container_width=True)
    else:
        st.caption("No history events recorded yet.")
