"""Shared Streamlit runtime context (settings, logging, DB, repository)."""

from __future__ import annotations

from typing import Tuple

import streamlit as st

from roboscout.config import Settings, get_settings
from roboscout.db import RoboScoutRepository, init_db
from roboscout.logging_config import configure_logging


def get_app_context() -> Tuple[Settings, RoboScoutRepository]:
    settings = get_settings()
    settings.ensure_directories()
    configure_logging(settings.resolve_path(settings.log_dir))
    db = init_db(settings.resolve_path(settings.db_path))
    return settings, RoboScoutRepository(db)


def render_safety_banner(settings: Settings) -> None:
    if settings.dry_run:
        st.info(
            "🛡️ **DRY-RUN MODE ENABLED** — Emails are simulated locally and will NOT be sent via Gmail API. "
            "Set `DRY_RUN=false` in `.env` only after verifying your OAuth setup and drafts.",
            icon="🛡️",
        )
    else:
        st.warning(
            "⚠️ **LIVE GMAIL MODE** — Individual explicit approval and per-email send confirmation "
            "are still strictly enforced. Scheduled auto-sending is permanently disabled.",
            icon="⚠️",
        )
