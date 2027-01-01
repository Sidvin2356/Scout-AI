"""Personalized email drafting restricted to verified published emails & resume facts."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import List, Optional, Tuple

from pydantic import BaseModel, Field

from roboscout.drafting.grounding_check import verify_draft_grounding
from roboscout.drafting.prompt_templates import DRAFTING_SYSTEM_INSTRUCTION, build_draft_prompt
from roboscout.schemas import (
    CandidateProfile,
    DiscoveredJob,
    EmailDraftContent,
    GroundingCheckResult,
    JobStatus,
    MatchBreakdown,
    VerificationResult,
)
from roboscout.security.hashing import compute_file_sha256

logger = logging.getLogger(__name__)


class _GeminiDraftOutput(BaseModel):
    subject: str
    body: str
    factual_claims: List[str] = Field(default_factory=list)


def _draft_deterministic(
    profile: CandidateProfile,
    discovered: DiscoveredJob,
    verification: VerificationResult,
    match: MatchBreakdown,
    recipient_email: str,
    recipient_source_url: str,
    attachment_path: Optional[str],
    attachment_sha256: Optional[str],
) -> EmailDraftContent:
    """Strictly factual fallback template built solely from CandidateProfile fields."""
    top_skills = match.matched_skills[:4] or [s.lower() for s in profile.skills[:4]]
    skill_line = ", ".join(top_skills) if top_skills else "robotics software engineering"

    edu_line = f"I am graduating in {profile.graduation_year}"
    if profile.education:
        first = profile.education[0]
        degree_str = " ".join(p for p in [first.degree, first.field_of_study] if p).strip()
        if degree_str:
            edu_line = f"I am pursuing {degree_str} at {first.institution} (graduating in {first.graduation_year or profile.graduation_year})"

    project_line = ""
    claims: List[str] = [edu_line]
    if profile.projects:
        proj = profile.projects[0]
        tech_part = f" using {', '.join(proj.technologies[:3])}" if proj.technologies else ""
        project_line = f"\n\nIn a recent project ({proj.name}), I worked on {proj.summary.rstrip('.')}{tech_part}."
        claims.append(f"Project: {proj.name}")
    elif profile.experiences:
        exp = profile.experiences[0]
        project_line = f"\n\nPreviously as {exp.role} at {exp.organization}, I contributed to practical engineering work relevant to this role."
        claims.append(f"Experience: {exp.role} at {exp.organization}")

    links_line = ""
    if profile.links:
        links_line = "\nPortfolio / Links: " + " | ".join(profile.links[:2])

    subject = f"Application: {discovered.title} — {profile.full_name} (Class of {profile.graduation_year})"
    body = (
        f"Hello {discovered.organization_name} Team,\n\n"
        f"{edu_line}, and I am very interested in the {discovered.title} opportunity. "
        f"My background aligns closely with the role in {skill_line}."
        f"{project_line}\n\n"
        f"I would welcome the opportunity to contribute to your team. "
        f"Please let me know if there are any additional details I can share.{links_line}\n\n"
        f"Best regards,\n{profile.full_name}"
        + (f"\n{profile.email}" if profile.email else "")
    )

    return EmailDraftContent(
        recipient_email=recipient_email,
        recipient_source_url=recipient_source_url,
        subject=subject,
        body=body,
        attachment_path=attachment_path,
        attachment_sha256=attachment_sha256,
        factual_claims=claims,
    )


def draft_application_email(
    profile: CandidateProfile,
    discovered: DiscoveredJob,
    verification: VerificationResult,
    match: MatchBreakdown,
    *,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.5-flash",
    attachment_path: Optional[Path | str] = None,
) -> Optional[Tuple[EmailDraftContent, GroundingCheckResult]]:
    """Generate a personalized draft ONLY for active jobs with explicitly published emails.

    Returns None for portal-only or inactive jobs (never guesses email addresses).
    """
    if verification.status != JobStatus.ACTIVE:
        return None
    if not verification.verified_emails:
        return None

    primary = verification.verified_emails[0]
    recipient_email = primary.email.strip().lower()
    recipient_source_url = primary.source_url.strip()

    att_str = str(attachment_path) if attachment_path and Path(attachment_path).is_file() else None
    att_hash = compute_file_sha256(att_str) if att_str else None

    draft: Optional[EmailDraftContent] = None
    if gemini_api_key.strip():
        try:
            from google import genai
            from google.genai import types

            client = genai.Client(api_key=gemini_api_key.strip())
            prompt = build_draft_prompt(profile, discovered, verification, match, recipient_email)
            resp = client.models.generate_content(
                model=gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=DRAFTING_SYSTEM_INSTRUCTION,
                    response_mime_type="application/json",
                    response_schema=_GeminiDraftOutput,
                    temperature=0.2,
                ),
            )
            generated = _GeminiDraftOutput.model_validate_json(resp.text)
            draft = EmailDraftContent(
                recipient_email=recipient_email,
                recipient_source_url=recipient_source_url,
                subject=generated.subject.strip(),
                body=generated.body.strip(),
                attachment_path=att_str,
                attachment_sha256=att_hash,
                factual_claims=generated.factual_claims,
            )
        except Exception as exc:
            logger.warning("Gemini drafting failed (%s); falling back to factual template.", exc)

    if draft is None:
        draft = _draft_deterministic(
            profile,
            discovered,
            verification,
            match,
            recipient_email,
            recipient_source_url,
            att_str,
            att_hash,
        )

    check = verify_draft_grounding(
        draft,
        profile,
        verification.verified_emails,
        job_text=verification.sanitized_description or discovered.snippet,
    )
    return draft, check
