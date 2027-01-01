"""Discovery-only daily scheduler.

SECURITY INVARIANT: This module MUST NEVER import `roboscout.sending`,
Gmail OAuth libraries, or trigger any email send action.
"""

from __future__ import annotations

import logging
from typing import Callable, Optional

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger

from roboscout.config import Settings, get_settings
from roboscout.db import RoboScoutRepository, init_db
from roboscout.graph.workflow import run_discovery_pipeline
from roboscout.logging_config import configure_logging

logger = logging.getLogger(__name__)


def run_once(
    settings: Optional[Settings] = None,
    *,
    trigger_source: str = "scheduled",
) -> dict:
    """Execute one discovery -> verification -> matching -> drafting run (never sends)."""
    cfg = settings or get_settings()
    cfg.ensure_directories()
    configure_logging(cfg.resolve_path(cfg.log_dir))
    db = init_db(cfg.resolve_path(cfg.db_path))
    repo = RoboScoutRepository(db)

    logger.info("Starting %s discovery-only pipeline run (dry_run=%s).", trigger_source, cfg.dry_run)
    summary = run_discovery_pipeline(
        settings=cfg,
        repo=repo,
        trigger_source=trigger_source,
    )
    logger.info("Discovery-only run finished: %s", summary)
    return summary


def start_daily_scheduler(
    *,
    hour: Optional[int] = None,
    minute: Optional[int] = None,
    job_fn: Optional[Callable[[], dict]] = None,
    settings: Optional[Settings] = None,
) -> None:
    """Run a blocking APScheduler cron triggering daily discovery ONLY."""
    cfg = settings or get_settings()
    cfg.ensure_directories()
    configure_logging(cfg.resolve_path(cfg.log_dir))
    run_hour = cfg.discovery_schedule_hour if hour is None else hour
    run_min = cfg.discovery_schedule_minute if minute is None else minute

    scheduler = BlockingScheduler()
    scheduler.add_job(
        job_fn or (lambda: run_once(cfg, trigger_source="scheduled")),
        trigger=CronTrigger(hour=run_hour, minute=run_min),
        id="roboscout_daily_discovery",
        name="RoboScout Daily Discovery (No Auto-Send)",
        replace_existing=True,
        max_instances=1,
    )
    logger.info(
        "Daily discovery scheduler started at %02d:%02d local time. Auto-sending is permanently DISABLED.",
        run_hour,
        run_min,
    )
    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Daily discovery scheduler stopped.")
