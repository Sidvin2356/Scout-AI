"""LangGraph nodes for discovery, verification, matching, and drafting (NO send node)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from roboscout.config import PROJECT_ROOT, Settings
from roboscout.db import RoboScoutRepository
from roboscout.discovery import (
    build_discovery_queries,
    deduplicate_jobs,
    discover_via_tavily,
    fetch_ashby_jobs,
    fetch_greenhouse_jobs,
    fetch_lever_jobs,
)
from roboscout.drafting import draft_application_email
from roboscout.graph.state import RoboScoutState
from roboscout.ingestion import build_candidate_profile
from roboscout.matching import match_job
from roboscout.schemas import CandidateProfile, DiscoveredJob, JobStatus, OrgType, VerificationResult
from roboscout.verification import verify_job

logger = logging.getLogger(__name__)


def _load_seed_boards(seed_path: Path) -> List[Dict[str, Any]]:
    if not seed_path.is_file():
        return []
    try:
        data = json.loads(seed_path.read_text(encoding="utf-8"))
        return list(data.get("boards") or [])
    except Exception as exc:
        logger.warning("Failed to load seed ATS boards from %s: %s", seed_path, exc)
        return []


def _default_profile(settings: Settings) -> CandidateProfile:
    return CandidateProfile(
        full_name="Candidate (Resume Pending)",
        graduation_year=settings.candidate_grad_year,
        summary="Placeholder profile until resume.pdf is ingested.",
        skills=["Python", "C++", "ROS2", "Computer Vision", "Reinforcement Learning", "MuJoCo", "Isaac Sim"],
        robotics_domains=["Physical AI", "Robotics Software", "Perception", "Autonomous Systems"],
        target_countries=settings.target_country_list,
    )


def make_nodes(
    settings: Settings,
    repo: RoboScoutRepository,
    *,
    discover_override: Optional[Callable[[Settings, CandidateProfile], List[DiscoveredJob]]] = None,
    verify_override: Optional[Callable[[DiscoveredJob, CandidateProfile], Tuple[VerificationResult, List[str]]]] = None,
    seed_boards_path: Optional[Path] = None,
    min_score_for_draft: int = 40,
):
    """Build LangGraph node callables bound to settings & repository (zero send access)."""
    boards_file = seed_boards_path or (PROJECT_ROOT / "scripts" / "seed_ats_boards.json")

    def load_profile_node(state: RoboScoutState) -> RoboScoutState:
        latest = repo.get_latest_candidate_profile()
        if latest:
            profile_id, profile = latest
            return {"profile_id": profile_id, "profile": profile}

        resume_file = settings.resolve_path(settings.resume_path)
        if resume_file.is_file():
            profile = build_candidate_profile(
                resume_file,
                gemini_api_key=settings.gemini_api_key,
                gemini_model=settings.gemini_model,
                graduation_year=settings.candidate_grad_year,
                target_countries=settings.target_country_list,
            )
        else:
            logger.warning("Resume not found at %s; using default profile for discovery.", resume_file)
            profile = _default_profile(settings)
        profile_id = repo.save_candidate_profile(profile)
        return {"profile_id": profile_id, "profile": profile}

    def discover_node(state: RoboScoutState) -> RoboScoutState:
        profile = state["profile"]
        errors = list(state.get("errors") or [])

        if discover_override is not None:
            raw = discover_override(settings, profile)
        else:
            raw = []
            # 1. Seeded public ATS boards (Greenhouse / Lever / Ashby)
            for board in _load_seed_boards(boards_file):
                ats = str(board.get("ats_type") or "").lower()
                slug = str(board.get("slug") or "").strip()
                name = str(board.get("name") or slug)
                org_type_str = str(board.get("org_type") or "unknown").lower()
                org_type = OrgType(org_type_str) if org_type_str in OrgType._value2member_map_ else OrgType.UNKNOWN
                if not slug:
                    continue
                if ats == "greenhouse":
                    raw.extend(
                        fetch_greenhouse_jobs(
                            slug,
                            organization_name=name,
                            org_type=org_type,
                            target_countries=settings.target_country_list,
                            timeout=settings.http_timeout_seconds,
                            max_retries=settings.max_retries,
                        )
                    )
                elif ats == "lever":
                    raw.extend(
                        fetch_lever_jobs(
                            slug,
                            organization_name=name,
                            org_type=org_type,
                            target_countries=settings.target_country_list,
                            timeout=settings.http_timeout_seconds,
                            max_retries=settings.max_retries,
                        )
                    )
                elif ats == "ashby":
                    raw.extend(
                        fetch_ashby_jobs(
                            slug,
                            organization_name=name,
                            org_type=org_type,
                            target_countries=settings.target_country_list,
                            timeout=settings.http_timeout_seconds,
                            max_retries=settings.max_retries,
                        )
                    )

            # 2. Tavily dynamic web search
            queries = build_discovery_queries(
                settings.target_country_list,
                graduation_year=profile.graduation_year,
            )
            raw.extend(
                discover_via_tavily(
                    queries,
                    api_key=settings.tavily_api_key,
                    max_results_per_query=settings.tavily_max_results_per_query,
                    max_retries=settings.max_retries,
                )
            )

        deduped = deduplicate_jobs(raw)[: settings.max_jobs_per_run]
        logger.info("Discovery node produced %d unique candidates (from %d raw).", len(deduped), len(raw))
        return {"discovered_jobs": deduped, "errors": errors}

    def verify_node(state: RoboScoutState) -> RoboScoutState:
        profile = state["profile"]
        run_id = state.get("run_id")
        verified_records = []
        errors = list(state.get("errors") or [])

        for job in state.get("discovered_jobs") or []:
            try:
                if verify_override is not None:
                    result, signals = verify_override(job, profile)
                else:
                    result, signals = verify_job(
                        job,
                        target_grad_year=profile.graduation_year,
                        candidate_email=profile.email,
                        timeout=settings.http_timeout_seconds,
                        max_retries=settings.max_retries,
                        enable_playwright_fallback=settings.enable_playwright_fallback,
                        playwright_timeout_ms=settings.playwright_timeout_ms,
                    )
                job_id = repo.upsert_verified_job(
                    job, result, discovery_run_id=run_id, injection_signals=signals
                )
                verified_records.append((job_id, job, result, signals))
            except Exception as exc:
                msg = f"Verify failed for {job.official_url}: {exc}"
                logger.warning(msg)
                errors.append(msg)

        return {"verified_records": verified_records, "errors": errors}

    def match_node(state: RoboScoutState) -> RoboScoutState:
        profile = state["profile"]
        profile_id = state["profile_id"]
        matched_records = []
        errors = list(state.get("errors") or [])

        for job_id, job, verification, _signals in state.get("verified_records") or []:
            try:
                breakdown = match_job(
                    profile,
                    job,
                    verification,
                    gemini_api_key=settings.gemini_api_key,
                    gemini_model=settings.gemini_model,
                )
                repo.save_match_score(job_id, profile_id, breakdown)
                matched_records.append((job_id, job, verification, breakdown))
            except Exception as exc:
                msg = f"Match failed for job_id={job_id}: {exc}"
                logger.warning(msg)
                errors.append(msg)

        return {"matched_records": matched_records, "errors": errors}

    def draft_node(state: RoboScoutState) -> RoboScoutState:
        profile = state["profile"]
        resume_file = settings.resolve_path(settings.resume_path)
        attachment = resume_file if resume_file.is_file() else None
        drafts_created = 0
        errors = list(state.get("errors") or [])

        for job_id, job, verification, breakdown in state.get("matched_records") or []:
            if verification.status != JobStatus.ACTIVE or not verification.verified_emails:
                continue
            if breakdown.total_score < min_score_for_draft:
                continue
            try:
                outcome = draft_application_email(
                    profile,
                    job,
                    verification,
                    breakdown,
                    gemini_api_key=settings.gemini_api_key,
                    gemini_model=settings.gemini_model,
                    attachment_path=attachment,
                )
                if outcome is None:
                    continue
                draft, check = outcome
                repo.upsert_email_draft(
                    job_id=job_id,
                    recipient_email=draft.recipient_email,
                    recipient_source_url=draft.recipient_source_url,
                    subject=draft.subject,
                    body=draft.body,
                    attachment_path=draft.attachment_path,
                    attachment_sha256=draft.attachment_sha256,
                    grounding_passed=check.passed,
                    grounding_issues=check.issues,
                )
                drafts_created += 1
            except Exception as exc:
                msg = f"Draft failed for job_id={job_id}: {exc}"
                logger.warning(msg)
                errors.append(msg)

        summary = {
            "run_id": state.get("run_id", 0),
            "trigger_source": state.get("trigger_source", "manual"),
            "jobs_discovered": len(state.get("discovered_jobs") or []),
            "jobs_verified": len(state.get("verified_records") or []),
            "jobs_matched": len(state.get("matched_records") or []),
            "drafts_created": drafts_created,
            "errors": len(errors),
        }
        return {"drafts_created": drafts_created, "errors": errors, "summary": summary}

    return {
        "load_profile": load_profile_node,
        "discover": discover_node,
        "verify": verify_node,
        "match": match_node,
        "draft": draft_node,
    }
