"""Explainable 100-point robotics career matching rubric."""

from __future__ import annotations

import re
from typing import List, Set

from roboscout.schemas import (
    CandidateProfile,
    DiscoveredJob,
    EligibilityStatus,
    JobStatus,
    MatchBreakdown,
    RoleType,
    VerificationResult,
)
from roboscout.utils.geo import ADDITIONAL_TECH_SKILLS, COUNTRY_NAMES, detect_domains

PRIORITY_ROBOTICS_SKILLS = (
    "physical ai",
    "embodied ai",
    "robotics software",
    "computer vision",
    "perception",
    "slam",
    "autonomous systems",
    "reinforcement learning",
    "isaac sim",
    "isaac lab",
    "mujoco",
    "ros2",
    "ros 2",
)


def _norm_tokens(items: List[str]) -> Set[str]:
    return {item.strip().lower() for item in items if item and item.strip()}


def _extract_job_skills(text: str) -> Set[str]:
    lower = text.lower()
    found: Set[str] = set()
    for skill in list(PRIORITY_ROBOTICS_SKILLS) + list(ADDITIONAL_TECH_SKILLS):
        if re.search(rf"\b{re.escape(skill)}\b", lower):
            found.add("ros2" if skill == "ros 2" else skill)
    return found


def _extract_candidate_skills(profile: CandidateProfile) -> Set[str]:
    chunks = list(profile.skills) + list(profile.robotics_domains) + list(profile.tools_and_simulators)
    for exp in profile.experiences:
        chunks.extend(exp.technologies)
    for proj in profile.projects:
        chunks.extend(proj.technologies)
    raw = _norm_tokens(chunks)
    # Also scan profile raw_text_excerpt for canonical terms
    if profile.raw_text_excerpt:
        raw |= _extract_job_skills(profile.raw_text_excerpt)
    # Normalize ros 2 -> ros2
    normalized = set()
    for item in raw:
        normalized.add("ros2" if item in ("ros 2", "ros") else item)
    return normalized


def _extract_evidence_quote(text: str, terms: List[str], limit: int = 3) -> List[str]:
    quotes: List[str] = []
    for line in text.splitlines():
        clean = line.strip()
        if len(clean) < 15:
            continue
        low = clean.lower()
        if any(t in low for t in terms):
            quotes.append(clean[:180])
        if len(quotes) >= limit:
            break
    return quotes


def score_job_deterministic(
    profile: CandidateProfile,
    discovered: DiscoveredJob,
    verification: VerificationResult,
) -> MatchBreakdown:
    """Compute a strictly bounded, explainable 100-point match score.

    Weights:
      - Skill & Tech Stack Match:        40 pts
      - Role & Domain Alignment:         25 pts
      - Eligibility & 2028 Fit:          20 pts
      - Location & Organization Fit:     15 pts
    """
    job_text = f"{discovered.title}\n{verification.sanitized_description or discovered.snippet}"
    job_domains = detect_domains(job_text)
    job_skills = _extract_job_skills(job_text)
    cand_skills = _extract_candidate_skills(profile)

    matched_skills = sorted(job_skills & cand_skills)
    missing_skills = sorted(job_skills - cand_skills)
    matched_domains = sorted(
        d for d in job_domains if d.lower() in cand_skills or d.lower() in " ".join(cand_skills)
    )

    reasons: List[str] = []
    risk_flags: List[str] = []

    # ── 1. Skill & Tech Stack Match (0–40) ──────────────────────────────────
    if job_skills:
        overlap_ratio = len(matched_skills) / len(job_skills)
        # Reward core robotics overlap + partial credit for strong domain presence
        skill_raw = round(overlap_ratio * 34) + min(6, len(matched_domains) * 2)
    else:
        skill_raw = min(20, len(job_domains) * 5)
    skill_score = max(0, min(40, skill_raw))
    if matched_skills:
        reasons.append(f"Matched {len(matched_skills)}/{max(1, len(job_skills))} technical skills: {', '.join(matched_skills[:8])}.")
    if missing_skills:
        risk_flags.append(f"Unmatched requirements to verify: {', '.join(missing_skills[:6])}.")

    # ── 2. Role & Domain Alignment (0–25) ───────────────────────────────────
    role_points_map = {
        RoleType.INTERNSHIP: 15,
        RoleType.RESEARCH: 14,
        RoleType.STUDENT_WORKER: 13,
        RoleType.GRADUATE: 12,
        RoleType.OTHER: 5,
    }
    role_base = role_points_map.get(verification.role_type, 5)
    domain_bonus = min(10, len(job_domains) * 3)
    role_score = max(0, min(25, role_base + domain_bonus))
    reasons.append(
        f"Role classified as '{verification.role_type.value}' with domains: {', '.join(job_domains) if job_domains else 'none detected'}."
    )

    # ── 3. Eligibility & Graduation Fit 2028 (0–20) ─────────────────────────
    elig_map = {
        EligibilityStatus.ELIGIBLE: 16,
        EligibilityStatus.UNCLEAR: 9,
        EligibilityStatus.INELIGIBLE: 0,
    }
    elig_base = elig_map.get(verification.eligibility_2028, 9)
    active_bonus = 4 if verification.status == JobStatus.ACTIVE else (2 if verification.status == JobStatus.UNVERIFIED else -10)
    eligibility_score = max(0, min(20, elig_base + active_bonus))
    reasons.append(f"2028 eligibility: {verification.eligibility_2028.value} — {verification.eligibility_notes}")
    if verification.status == JobStatus.EXPIRED:
        risk_flags.append("Posting appears expired or closed.")
    elif verification.status == JobStatus.UNVERIFIED:
        risk_flags.append("Could not verify active HTTP status; inspect official link manually.")
    if verification.eligibility_2028 == EligibilityStatus.INELIGIBLE:
        risk_flags.append("May be ineligible for Class of 2028 students.")

    # ── 4. Location & Organization Fit (0–15) ───────────────────────────────
    target_set = {c.upper() for c in profile.target_countries}
    cc = (verification.country_code or discovered.country_code or "").upper()
    if cc and cc in target_set:
        loc_score = 12
        reasons.append(f"Target country match: {COUNTRY_NAMES.get(cc, cc)} ({cc}).")
    elif verification.work_mode == "remote":
        loc_score = 8
        risk_flags.append("Remote role; verify country/timezone work authorization.")
    else:
        loc_score = 2
        risk_flags.append(f"Location '{verification.location_raw or 'unknown'}' not confirmed in target countries.")

    if discovered.org_type.value in ("startup", "mnc", "research_lab"):
        loc_score = min(15, loc_score + 3)
        reasons.append(f"Organization type: {discovered.org_type.value}.")

    location_score = max(0, min(15, loc_score))
    total_score = max(0, min(100, skill_score + role_score + eligibility_score + location_score))

    evidence_quotes = _extract_evidence_quote(
        verification.sanitized_description or discovered.snippet,
        matched_skills + [d.lower() for d in job_domains[:3]],
        limit=3,
    )

    return MatchBreakdown(
        total_score=total_score,
        skill_score=skill_score,
        role_score=role_score,
        eligibility_score=eligibility_score,
        location_score=location_score,
        matched_skills=matched_skills,
        missing_skills=missing_skills,
        matched_domains=matched_domains or job_domains,
        reasons=reasons,
        risk_flags=risk_flags,
        evidence_quotes=evidence_quotes,
        scoring_method="deterministic",
    )
