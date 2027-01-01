"""Grounding and safety verification for drafted outreach emails."""

from __future__ import annotations

import re
from typing import List, Set

from roboscout.schemas import (
    CandidateProfile,
    EmailDraftContent,
    GroundingCheckResult,
    VerifiedEmailContact,
)
from roboscout.security.email_guard import is_valid_published_email
from roboscout.security.sanitizer import detect_injection_signals
from roboscout.utils.geo import ADDITIONAL_TECH_SKILLS

_PLACEHOLDER_RE = re.compile(r"\[(?:insert|your|company|role|date|name|link)[^\]]*\]|\bTODO\b|\bTBD\b", re.I)
_EMAIL_IN_BODY_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")

_CHECKED_TECH_TERMS = set(ADDITIONAL_TECH_SKILLS) | {
    "ros2",
    "isaac sim",
    "isaac lab",
    "mujoco",
    "slam",
    "reinforcement learning",
    "computer vision",
    "physical ai",
    "autonomous systems",
}


def _candidate_corpus(profile: CandidateProfile) -> str:
    parts: List[str] = [
        profile.full_name,
        profile.summary,
        str(profile.graduation_year),
        profile.raw_text_excerpt,
        " ".join(profile.skills),
        " ".join(profile.robotics_domains),
        " ".join(profile.tools_and_simulators),
        " ".join(profile.links),
        " ".join(profile.publications),
        " ".join(profile.awards),
    ]
    for e in profile.education:
        parts.extend([e.institution, e.degree, e.field_of_study, e.gpa or "", e.evidence])
    for ex in profile.experiences:
        parts.extend([ex.organization, ex.role, ex.duration, ex.evidence, " ".join(ex.highlights), " ".join(ex.technologies)])
    for p in profile.projects:
        parts.extend([p.name, p.summary, p.evidence, " ".join(p.technologies), " ".join(p.metrics_or_outcomes)])
    return " ".join(parts).lower()


def verify_draft_grounding(
    draft: EmailDraftContent,
    profile: CandidateProfile,
    verified_contacts: List[VerifiedEmailContact],
    *,
    job_text: str = "",
) -> GroundingCheckResult:
    """Block unverified recipients, prompt-injection artifacts, placeholders, or ungrounded claims."""
    issues: List[str] = []
    warnings: List[str] = []

    recipient = draft.recipient_email.strip().lower()
    allowed_map = {c.email.lower(): c.source_url for c in verified_contacts}
    if not is_valid_published_email(recipient, candidate_email=profile.email):
        issues.append(f"Recipient email '{recipient}' is not a valid published recruitment address.")
    elif recipient not in allowed_map:
        issues.append(
            f"Recipient email '{recipient}' does not match any verbatim verified email extracted for this job."
        )
    elif not draft.recipient_source_url.strip():
        issues.append("Missing source URL documenting where recipient email was published.")

    if not draft.subject.strip():
        issues.append("Email subject is empty.")
    if len(draft.body.strip()) < 40:
        issues.append("Email body is too short.")

    combined = f"{draft.subject}\n{draft.body}"
    if _PLACEHOLDER_RE.search(combined):
        issues.append("Draft contains unfilled placeholder tokens (e.g., [Insert ...], TODO, TBD).")

    injection_hits = detect_injection_signals(combined)
    if injection_hits:
        issues.append(f"Draft contains suspicious prompt-injection phrases: {injection_hits}.")

    # Check if body claims any technical skill missing from candidate profile AND mentioned as candidate experience
    corpus = _candidate_corpus(profile)
    job_lower = job_text.lower()
    body_lower = draft.body.lower()
    suspicious_skills: Set[str] = set()
    for term in _CHECKED_TECH_TERMS:
        if re.search(rf"\b(?:experience with|proficient in|built with|using|worked with|skilled in)\s+[^.\n]{{0,50}}\b{re.escape(term)}\b", body_lower):
            if term not in corpus and term.replace("ros2", "ros 2") not in corpus:
                suspicious_skills.add(term)
        elif term not in corpus and term in body_lower and term not in job_lower:
            suspicious_skills.add(term)
    if suspicious_skills:
        issues.append(
            f"Draft references technical skills not found in resume profile: {sorted(suspicious_skills)}."
        )

    # Warn if draft mentions unexpected email addresses inside body
    allowed_body_emails = {recipient} | ({profile.email.lower()} if profile.email else set())
    for found_email in _EMAIL_IN_BODY_RE.findall(draft.body):
        if found_email.lower() not in allowed_body_emails:
            warnings.append(f"Body mentions additional email address: {found_email}")

    return GroundingCheckResult(passed=not issues, issues=issues, warnings=warnings)
