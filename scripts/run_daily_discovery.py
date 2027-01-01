"""CLI entrypoint for scheduled or one-shot discovery (never sends emails)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from roboscout.scheduling.daily_discovery import run_once, start_daily_scheduler  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="RoboScout AI discovery-only runner (NEVER sends emails automatically)."
    )
    parser.add_argument(
        "--daemon",
        action="store_true",
        help="Keep running and execute daily at DISCOVERY_SCHEDULE_HOUR:MINUTE.",
    )
    parser.add_argument("--hour", type=int, default=None, help="Schedule hour (0-23).")
    parser.add_argument("--minute", type=int, default=None, help="Schedule minute (0-59).")
    args = parser.parse_args()

    if args.daemon:
        start_daily_scheduler(hour=args.hour, minute=args.minute)
    else:
        summary = run_once(trigger_source="scheduled")
        print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
