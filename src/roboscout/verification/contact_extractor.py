"""Explicitly published recruitment contact extraction."""

from __future__ import annotations

from typing import List, Optional

from roboscout.schemas import VerifiedEmailContact
from roboscout.security.email_guard import extract_verified_emails

_RECRUITMENT_CONTEXT_HINTS = (
    "career",
    "recruit",
    "talent",
    "intern",
    "jobs",
    "hiring",
    "apply",
    "application",
    "hr",
    "people",
    "join",
    "send your",
    "cv",
    "resume",
)


def extract_job_contacts(
    source_url: str,
    plain_text: str,
    raw_html: Optional[str] = None,
    candidate_email: Optional[str] = None,
) -> List[VerifiedEmailContact]:
    """Extract only verbatim published emails, prioritizing recruitment-contextual addresses."""
    contacts = extract_verified_emails(
        source_url=source_url,
        plain_text=plain_text,
        raw_html=raw_html,
        candidate_email=candidate_email,
    )

    def _priority(contact: VerifiedEmailContact) -> int:
        combined = f"{contact.email} {contact.evidence_snippet}".lower()
        score = sum(1 for hint in _RECRUITMENT_CONTEXT_HINTS if hint in combined)
        return -score

    return sorted(contacts, key=_priority)
