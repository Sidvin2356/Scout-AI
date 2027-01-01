"""Verify active vacancies, 2028 eligibility, location, and application mode."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List, Optional, Tuple

import httpx

from roboscout.schemas import (
    ApplyMode,
    ATSType,
    DiscoveredJob,
    EligibilityStatus,
    JobStatus,
    RoleType,
    VerificationResult,
)
from roboscout.security.sanitizer import detect_injection_signals, sanitize_html_to_text
from roboscout.utils.geo import detect_country_code, detect_work_mode
from roboscout.verification.contact_extractor import extract_job_contacts
from roboscout.verification.fetcher import fetch_page

_EXPIRED_PATTERNS = (
    re.compile(r"\bno\s+longer\s+accepting\s+applications\b", re.I),
    re.compile(r"\bthis\s+(?:job|position|role)\s+(?:has\s+been\s+|is\s+)?(?:closed|filled|expired|removed)\b", re.I),
    re.compile(r"\bjob\s+not\s+found\b", re.I),
    re.compile(r"\bpage\s+not\s+found\b", re.I),
    re.compile(r"\bapplications?\s+(?:are|is)\s+now\s+closed\b", re.I),
)

_PORTAL_HINTS = (
    "apply now",
    "apply online",
    "submit your application",
    "application portal",
    "greenhouse.io",
    "lever.co",
    "ashbyhq.com",
    "workday",
    "smartrecruiters",
    "apply via",
)


def classify_role_type(title: str, text: str) -> RoleType:
    combined_title = title.lower()
    if any(k in combined_title for k in ("intern", "internship", "praktikum", "stage ")):
        return RoleType.INTERNSHIP
    if any(k in combined_title for k in ("working student", "werkstudent", "student assistant", "hiwi")):
        return RoleType.STUDENT_WORKER
    if any(k in combined_title for k in ("research assistant", "research engineer", "thesis", "phd", "fellow")):
        return RoleType.RESEARCH
    if any(k in combined_title for k in ("graduate", "new grad", "entry level", "junior", "associate")):
        return RoleType.GRADUATE

    lower = text[:2500].lower()
    if "internship" in lower or "intern " in lower:
        return RoleType.INTERNSHIP
    if "working student" in lower or "werkstudent" in lower:
        return RoleType.STUDENT_WORKER
    if "research assistant" in lower or "master thesis" in lower or "bachelor thesis" in lower:
        return RoleType.RESEARCH
    if "new grad" in lower or "graduate program" in lower:
        return RoleType.GRADUATE
    return RoleType.OTHER


def assess_eligibility_2028(
    title: str,
    text: str,
    target_grad_year: int = 2028,
) -> Tuple[EligibilityStatus, str]:
    """Heuristically assess eligibility for a student graduating in 2028."""
    combined = f"{title}\n{text[:4000]}".lower()

    if any(k in combined for k in ("senior ", "staff ", "principal ", "director ", "head of ", "vp ")):
        return EligibilityStatus.INELIGIBLE, "Seniority title indicates experienced full-time role."
    if re.search(r"\b(?:[5-9]|1\d)\+?\s+years?\s+of\s+(?:industry\s+|professional\s+)?experience\b", combined):
        return EligibilityStatus.INELIGIBLE, "Requires 5+ years of experience."
    if "must have graduated" in combined and str(target_grad_year) not in combined:
        return EligibilityStatus.INELIGIBLE, "Requires prior graduation before 2028."

    # Strong positive indicators for Class of 2028
    if str(target_grad_year) in combined:
        return EligibilityStatus.ELIGIBLE, f"Explicitly references graduation year {target_grad_year}."
    if re.search(r"\b(?:intern|internship|working\s+student|werkstudent|student\s+assistant|praktikum)\b", combined):
        if re.search(r"\b(?:currently\s+enrolled|pursuing\s+a\s+(?:bachelor|master|degree)|undergraduate|b\.?tech|b\.?sc|m\.?sc|student)\b", combined):
            return EligibilityStatus.ELIGIBLE, "Accepts currently enrolled students / interns."
        return EligibilityStatus.ELIGIBLE, "Internship / student role open to current students."
    if "new grad" in combined or "graduate" in combined:
        return EligibilityStatus.UNCLEAR, f"Graduate role; verify whether {target_grad_year} graduation timeline matches."
    return EligibilityStatus.UNCLEAR, "Eligibility timeline not explicitly stated; verify on official page."


def _extract_application_instructions(text: str, verified_emails_count: int) -> str:
    snippets: List[str] = []
    for line in text.splitlines():
        low = line.lower()
        if any(k in low for k in ("how to apply", "apply via", "apply by", "send your cv", "send resume", "mailto", "application deadline", "apply online")):
            snippets.append(line.strip()[:240])
        if len(snippets) >= 4:
            break
    if not snippets:
        if verified_emails_count > 0:
            return "Published recruitment email found on official posting."
        return "Apply directly through the official career portal URL."
    return " | ".join(snippets)


def verify_job(
    discovered: DiscoveredJob,
    *,
    target_grad_year: int = 2028,
    candidate_email: Optional[str] = None,
    timeout: float = 20.0,
    max_retries: int = 3,
    enable_playwright_fallback: bool = True,
    playwright_timeout_ms: int = 25000,
    client: Optional[httpx.Client] = None,
    resolve_dns: bool = True,
    prefer_embedded_ats_content: bool = True,
) -> Tuple[VerificationResult, List[str]]:
    """Verify vacancy status, eligibility, location, and verbatim published emails.

    Returns:
        (VerificationResult, detected_injection_signals)
    """
    now = datetime.now(timezone.utc)
    source_urls = list(dict.fromkeys([discovered.official_url, discovered.source_url]))
    raw_html = discovered.raw_description or ""
    plain_text = ""
    final_url = discovered.official_url
    fetch_method = "ats_api" if discovered.ats_type != ATSType.CUSTOM and discovered.raw_description else "http"
    status = JobStatus.UNVERIFIED
    notes: List[str] = []

    if prefer_embedded_ats_content and discovered.ats_type != ATSType.CUSTOM and discovered.raw_description:
        plain_text = sanitize_html_to_text(discovered.raw_description)
        status = JobStatus.ACTIVE
        notes.append(f"Verified directly via public {discovered.ats_type.value} API feed.")
    else:
        fetched = fetch_page(
            discovered.official_url,
            timeout=timeout,
            max_retries=max_retries,
            enable_playwright_fallback=enable_playwright_fallback,
            playwright_timeout_ms=playwright_timeout_ms,
            client=client,
            resolve_dns=resolve_dns,
        )
        fetch_method = fetched.fetch_method
        final_url = fetched.final_url
        if final_url not in source_urls:
            source_urls.append(final_url)

        if fetched.error:
            notes.append(f"Fetch error: {fetched.error}")
            plain_text = sanitize_html_to_text(discovered.snippet)
            status = JobStatus.UNVERIFIED
        elif fetched.status_code in (404, 410):
            notes.append(f"HTTP {fetched.status_code}: posting appears removed or expired.")
            status = JobStatus.EXPIRED
            plain_text = fetched.plain_text
            raw_html = fetched.raw_html
        elif 200 <= fetched.status_code < 300:
            raw_html = fetched.raw_html
            plain_text = fetched.plain_text
            status = JobStatus.ACTIVE
            notes.append(f"Verified HTTP {fetched.status_code} via {fetch_method}.")
        else:
            notes.append(f"HTTP {fetched.status_code}: could not confirm active status.")
            plain_text = fetched.plain_text or sanitize_html_to_text(discovered.snippet)
            raw_html = fetched.raw_html
            status = JobStatus.UNVERIFIED

    # Check for explicit closure language even on HTTP 200 pages
    if status == JobStatus.ACTIVE and any(pat.search(plain_text) for pat in _EXPIRED_PATTERNS):
        status = JobStatus.EXPIRED
        notes.append("Page text indicates applications are closed or position is filled.")

    injection_signals = detect_injection_signals(plain_text)
    if injection_signals:
        notes.append(f"Untrusted content warning: detected injection signals {injection_signals}.")

    email_source = final_url if fetch_method != "ats_api" else discovered.official_url
    verified_emails = extract_job_contacts(
        source_url=email_source,
        plain_text=plain_text,
        raw_html=raw_html,
        candidate_email=candidate_email,
    )

    lower_all = f"{final_url}\n{plain_text}".lower()
    has_portal = (
        discovered.ats_type != ATSType.CUSTOM
        or any(hint in lower_all for hint in _PORTAL_HINTS)
    )
    if verified_emails and has_portal:
        apply_mode = ApplyMode.BOTH
    elif verified_emails:
        apply_mode = ApplyMode.EMAIL
    else:
        apply_mode = ApplyMode.PORTAL

    role_type = classify_role_type(discovered.title, plain_text)
    eligibility, elig_notes = assess_eligibility_2028(
        discovered.title, plain_text, target_grad_year=target_grad_year
    )
    country_code = (
        discovered.country_code
        or detect_country_code(f"{discovered.location_raw} {discovered.title} {plain_text[:1500]}")
    )
    work_mode = detect_work_mode(f"{discovered.location_raw} {plain_text[:1500]}")
    instructions = _extract_application_instructions(plain_text, len(verified_emails))

    return (
        VerificationResult(
            official_url=discovered.official_url,
            final_url=final_url,
            status=status,
            apply_mode=apply_mode,
            role_type=role_type,
            country_code=country_code,
            location_raw=discovered.location_raw,
            work_mode=work_mode,
            eligibility_2028=eligibility,
            eligibility_notes=elig_notes,
            application_instructions=instructions,
            sanitized_description=plain_text[:18000],
            verified_emails=verified_emails,
            source_urls=source_urls,
            fetch_method=fetch_method,
            verification_notes=" ".join(notes),
            fetched_at=now,
        ),
        injection_signals,
    )
