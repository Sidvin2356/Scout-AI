"""LangGraph workflow state (strictly excludes sending credentials and send actions)."""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple, TypedDict

from roboscout.schemas import (
    CandidateProfile,
    DiscoveredJob,
    MatchBreakdown,
    VerificationResult,
)


class RoboScoutState(TypedDict, total=False):
    run_id: int
    trigger_source: str
    profile_id: int
    profile: CandidateProfile
    discovered_jobs: List[DiscoveredJob]
    verified_records: List[Tuple[int, DiscoveredJob, VerificationResult, List[str]]]
    matched_records: List[Tuple[int, DiscoveredJob, VerificationResult, MatchBreakdown]]
    drafts_created: int
    errors: List[str]
    summary: Dict[str, int | str]
