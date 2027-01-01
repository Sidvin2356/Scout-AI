"""Render job details, match score breakdown, and verified source links."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st


def render_job_summary(job: Dict[str, Any]) -> None:
    score = job.get("total_score")
    score_label = f"{score}/100" if score is not None else "Unscored"
    col1, col2, col3, col4 = st.columns([3, 1, 1, 1])
    with col1:
        st.markdown(f"**{job['title']}** — {job['organization_name']}")
        st.caption(
            f"Type: `{job.get('role_type', 'other')}` | Org: `{job.get('org_type', 'unknown')}` | "
            f"Location: {job.get('location_raw') or 'Unspecified'} (`{job.get('country_code') or '?'}`) | "
            f"Mode: `{job.get('work_mode', 'unknown')}`"
        )
    with col2:
        st.metric("Match", score_label)
    with col3:
        st.markdown(f"**Status**\n`{job.get('status', 'unverified')}`")
    with col4:
        st.markdown(f"**Apply**\n`{job.get('apply_mode', 'portal')}`")

    if job.get("injection_signals"):
        st.warning(
            f"Untrusted content warning: suspicious prompt-injection patterns were stripped/ignored: "
            f"`{', '.join(job['injection_signals'])}`"
        )

    st.markdown(f"Official posting: [{job['official_url']}]({job['official_url']})")
    if job.get("application_instructions"):
        st.caption(f"Application instructions: {job['application_instructions']}")

    breakdown = job.get("breakdown")
    if breakdown:
        st.markdown("**Score Breakdown**")
        b1, b2, b3, b4 = st.columns(4)
        b1.metric("Skills", f"{breakdown['skill_score']}/40")
        b2.metric("Role & Domain", f"{breakdown['role_score']}/25")
        b3.metric("2028 Eligibility", f"{breakdown['eligibility_score']}/20")
        b4.metric("Location & Org", f"{breakdown['location_score']}/15")

        if breakdown.get("matched_skills"):
            st.caption("Matched skills: " + ", ".join(breakdown["matched_skills"]))
        if breakdown.get("missing_skills"):
            st.caption("Skills to review: " + ", ".join(breakdown["missing_skills"][:8]))
        for reason in breakdown.get("reasons", []):
            st.write(f"- {reason}")
        for flag in breakdown.get("risk_flags", []):
            st.write(f"- Risk: {flag}")
        if breakdown.get("evidence_quotes"):
            with st.expander("Evidence quotes from posting (untrusted text)"):
                for q in breakdown["evidence_quotes"]:
                    st.text(q)
