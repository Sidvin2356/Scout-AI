"""Compiled LangGraph pipeline for RoboScout AI (strictly NO email send node)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from langgraph.graph import END, START, StateGraph

from roboscout.config import Settings
from roboscout.db import RoboScoutRepository
from roboscout.graph.nodes import make_nodes
from roboscout.graph.state import RoboScoutState
from roboscout.schemas import CandidateProfile, DiscoveredJob, VerificationResult


def build_discovery_graph(
    settings: Settings,
    repo: RoboScoutRepository,
    *,
    discover_override: Optional[Callable[[Settings, CandidateProfile], List[DiscoveredJob]]] = None,
    verify_override: Optional[Callable[[DiscoveredJob, CandidateProfile], Tuple[VerificationResult, List[str]]]] = None,
    seed_boards_path: Optional[Path] = None,
    min_score_for_draft: int = 40,
):
    """Compile the LangGraph workflow: load_profile -> discover -> verify -> match -> draft -> END."""
    nodes = make_nodes(
        settings,
        repo,
        discover_override=discover_override,
        verify_override=verify_override,
        seed_boards_path=seed_boards_path,
        min_score_for_draft=min_score_for_draft,
    )
    graph = StateGraph(RoboScoutState)
    for name, fn in nodes.items():
        graph.add_node(name, fn)

    graph.add_edge(START, "load_profile")
    graph.add_edge("load_profile", "discover")
    graph.add_edge("discover", "verify")
    graph.add_edge("verify", "match")
    graph.add_edge("match", "draft")
    graph.add_edge("draft", END)
    return graph.compile()


def run_discovery_pipeline(
    settings: Settings,
    repo: RoboScoutRepository,
    *,
    trigger_source: str = "manual",
    discover_override: Optional[Callable[[Settings, CandidateProfile], List[DiscoveredJob]]] = None,
    verify_override: Optional[Callable[[DiscoveredJob, CandidateProfile], Tuple[VerificationResult, List[str]]]] = None,
    seed_boards_path: Optional[Path] = None,
    min_score_for_draft: int = 40,
) -> Dict[str, int | str]:
    """Run the discovery-to-draft LangGraph workflow and persist run telemetry."""
    run_id = repo.start_discovery_run(trigger_source=trigger_source)
    compiled = build_discovery_graph(
        settings,
        repo,
        discover_override=discover_override,
        verify_override=verify_override,
        seed_boards_path=seed_boards_path,
        min_score_for_draft=min_score_for_draft,
    )
    try:
        final_state = compiled.invoke({"run_id": run_id, "trigger_source": trigger_source, "errors": []})
        summary = dict(final_state.get("summary") or {})
        repo.finish_discovery_run(
            run_id,
            status="completed",
            jobs_discovered=int(summary.get("jobs_discovered", 0)),
            jobs_verified=int(summary.get("jobs_verified", 0)),
            jobs_matched=int(summary.get("jobs_matched", 0)),
            drafts_created=int(summary.get("drafts_created", 0)),
            error_message="; ".join(final_state.get("errors") or [])[:1000] or None,
        )
        return summary
    except Exception as exc:
        repo.finish_discovery_run(run_id, status="failed", error_message=str(exc)[:1000])
        raise
