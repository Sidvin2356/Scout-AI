"""Sidebar filter controls for job discovery & review queue."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st


def render_job_filters() -> Dict[str, Any]:
    with st.sidebar:
        st.header("Filter Opportunities")
        search_query = st.text_input("Search title / org / skills", value="")
        countries = st.multiselect(
            "Countries",
            options=["IN", "DE", "CH", "NL", "SG"],
            default=["IN", "DE", "CH", "NL", "SG"],
        )
        org_types = st.multiselect(
            "Organization type",
            options=["startup", "mnc", "research_lab", "unknown"],
            default=[],
        )
        statuses = st.multiselect(
            "Vacancy status",
            options=["active", "unverified", "expired"],
            default=["active", "unverified"],
        )
        apply_modes = st.multiselect(
            "Application mode",
            options=["email", "both", "portal"],
            default=[],
        )
        min_score = st.slider("Minimum match score", min_value=0, max_value=100, value=0, step=5)

    return {
        "search_query": search_query,
        "countries": countries or None,
        "org_types": org_types or None,
        "statuses": statuses or None,
        "apply_modes": apply_modes or None,
        "min_score": min_score,
    }
