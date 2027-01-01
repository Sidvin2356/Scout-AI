"""Shared Pydantic schemas for RoboScout AI."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class CountryCode(str, Enum):
    IN = "IN"
    DE = "DE"
    CH = "CH"
    NL = "NL"
    SG = "SG"


class OrgType(str, Enum):
    STARTUP = "startup"
    MNC = "mnc"
    RESEARCH_LAB = "research_lab"
    UNKNOWN = "unknown"


class ATSType(str, Enum):
    GREENHOUSE = "greenhouse"
    LEVER = "lever"
    ASHBY = "ashby"
    CUSTOM = "custom"


class RoleType(str, Enum):
    INTERNSHIP = "internship"
    GRADUATE = "graduate"
    RESEARCH = "research"
    STUDENT_WORKER = "student_worker"
    OTHER = "other"


class ApplyMode(str, Enum):
    EMAIL = "email"
    PORTAL = "portal"
    BOTH = "both"


class JobStatus(str, Enum):
    ACTIVE = "active"
    EXPIRED = "expired"
    UNVERIFIED = "unverified"


class EligibilityStatus(str, Enum):
    ELIGIBLE = "eligible"
    UNCLEAR = "unclear"
    INELIGIBLE = "ineligible"


class DraftStatus(str, Enum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    PENDING_SEND = "PENDING_SEND"
    SENT = "SENT"
    DRY_RUN_SENT = "DRY_RUN_SENT"
    FAILED = "FAILED"
    SEND_UNKNOWN = "SEND_UNKNOWN"


class ApprovalDecision(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    INVALIDATED = "INVALIDATED"


# ── Candidate Profile ────────────────────────────────────────────────────────

class EducationEntry(BaseModel):
    institution: str
    degree: str
    field_of_study: str = ""
    start_year: Optional[int] = None
    graduation_year: Optional[int] = None
    gpa: Optional[str] = None
    evidence: str = ""


class ProjectEntry(BaseModel):
    name: str
    summary: str
    technologies: List[str] = Field(default_factory=list)
    metrics_or_outcomes: List[str] = Field(default_factory=list)
    url: Optional[str] = None
    evidence: str = ""


class ExperienceEntry(BaseModel):
    organization: str
    role: str
    duration: str = ""
    highlights: List[str] = Field(default_factory=list)
    technologies: List[str] = Field(default_factory=list)
    evidence: str = ""


class CandidateProfile(BaseModel):
    """Strictly factual representation extracted from resume.pdf."""

    model_config = ConfigDict(extra="ignore")

    full_name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    location: Optional[str] = None
    links: List[str] = Field(default_factory=list)
    graduation_year: int = 2028
    summary: str = ""
    education: List[EducationEntry] = Field(default_factory=list)
    skills: List[str] = Field(default_factory=list)
    robotics_domains: List[str] = Field(default_factory=list)
    tools_and_simulators: List[str] = Field(default_factory=list)
    experiences: List[ExperienceEntry] = Field(default_factory=list)
    projects: List[ProjectEntry] = Field(default_factory=list)
    publications: List[str] = Field(default_factory=list)
    awards: List[str] = Field(default_factory=list)
    languages: List[str] = Field(default_factory=list)
    target_countries: List[str] = Field(default_factory=lambda: ["IN", "DE", "CH", "NL", "SG"])
    resume_sha256: Optional[str] = None
    raw_text_excerpt: str = ""


# ── Discovery & Verification ─────────────────────────────────────────────────

class DiscoveredJob(BaseModel):
    """Raw job candidate discovered via Tavily or ATS API before verification."""

    title: str
    organization_name: str
    official_url: str
    source_url: str
    ats_type: ATSType = ATSType.CUSTOM
    ats_board_slug: Optional[str] = None
    org_type: OrgType = OrgType.UNKNOWN
    location_raw: str = ""
    country_code: Optional[str] = None
    snippet: str = ""
    raw_description: str = ""
    published_at: Optional[str] = None
    raw_metadata: Dict[str, Any] = Field(default_factory=dict)


class VerifiedEmailContact(BaseModel):
    """Explicitly published recruitment email backed by verbatim source proof."""

    email: str
    source_url: str
    evidence_snippet: str
    extraction_method: str = "verbatim_text"  # verbatim_text | mailto_link


class VerificationResult(BaseModel):
    """Outcome of verifying an active posting, eligibility, and contacts."""

    official_url: str
    final_url: str
    status: JobStatus = JobStatus.UNVERIFIED
    apply_mode: ApplyMode = ApplyMode.PORTAL
    role_type: RoleType = RoleType.OTHER
    country_code: Optional[str] = None
    location_raw: str = ""
    work_mode: str = "unknown"
    eligibility_2028: EligibilityStatus = EligibilityStatus.UNCLEAR
    eligibility_notes: str = ""
    application_instructions: str = ""
    sanitized_description: str = ""
    verified_emails: List[VerifiedEmailContact] = Field(default_factory=list)
    source_urls: List[str] = Field(default_factory=list)
    fetch_method: str = "http"  # http | playwright | ats_api
    verification_notes: str = ""
    fetched_at: Optional[datetime] = None


# ── Matching ─────────────────────────────────────────────────────────────────

class MatchBreakdown(BaseModel):
    """Explainable 100-point scoring breakdown."""

    total_score: int = Field(ge=0, le=100)
    skill_score: int = Field(ge=0, le=40)
    role_score: int = Field(ge=0, le=25)
    eligibility_score: int = Field(ge=0, le=20)
    location_score: int = Field(ge=0, le=15)
    matched_skills: List[str] = Field(default_factory=list)
    missing_skills: List[str] = Field(default_factory=list)
    matched_domains: List[str] = Field(default_factory=list)
    reasons: List[str] = Field(default_factory=list)
    risk_flags: List[str] = Field(default_factory=list)
    evidence_quotes: List[str] = Field(default_factory=list)
    scoring_method: str = "hybrid"  # deterministic | hybrid


# ── Drafting & Approval ──────────────────────────────────────────────────────

class EmailDraftContent(BaseModel):
    recipient_email: str
    recipient_source_url: str
    subject: str
    body: str
    attachment_path: Optional[str] = None
    attachment_sha256: Optional[str] = None
    factual_claims: List[str] = Field(default_factory=list)


class GroundingCheckResult(BaseModel):
    passed: bool
    issues: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class SendOutcome(BaseModel):
    success: bool
    status: DraftStatus
    is_dry_run: bool
    gmail_message_id: Optional[str] = None
    thread_id: Optional[str] = None
    error_message: Optional[str] = None
    payload_hash: str
