"""Tests ensuring daily scheduler script is discovery-only."""

from __future__ import annotations

from pathlib import Path


def test_daily_discovery_script_has_no_send_references() -> None:
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_daily_discovery.py"
    text = script.read_text(encoding="utf-8")
    assert "send_approved_draft" not in text
    assert "gmail" not in text.lower()
    assert "roboscout.sending" not in text
