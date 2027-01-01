"""Structured CandidateProfile builder using Gemini API with deterministic fallback."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import List, Optional

from roboscout.ingestion.pdf_parser import extract_text_from_pdf
from roboscout.schemas import CandidateProfile
from roboscout.utils.geo import ADDITIONAL_TECH_SKILLS, detect_domains

logger = logging.getLogger(__name__)

_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})\b")
_URL_RE = re.compile(r"https?://[^\s,)>]+", re.I)
_YEAR_RE = re.compile(r"\b(202[4-9]|203[0-5])\b")


def _extract_profile_deterministic(
    resume_text: str,
    *,
    graduation_year: int,
    target_countries: List[str],
    resume_sha256: Optional[str],
) -> CandidateProfile:
    """Fallback factual extractor when Gemini API key is absent (also useful for offline tests)."""
    lines = [ln.strip() for ln in resume_text.splitlines() if ln.strip() and not ln.startswith("--- Page")]
    full_name = lines[0][:80] if lines else "Candidate"
    email_match = _EMAIL_RE.search(resume_text)
    links = list(dict.fromkeys(_URL_RE.findall(resume_text)))[:10]

    lower = resume_text.lower()
    skills = [s for s in ADDITIONAL_TECH_SKILLS if re.search(rf"\b{re.escape(s)}\b", lower)]
    domains = detect_domains(resume_text)
    simulators = [s for s in ("isaac sim", "isaac lab", "mujoco", "gazebo", "ros2", "ros 2") if s in lower]

    grad_year = graduation_year
    for m in _YEAR_RE.finditer(resume_text):
        yr = int(m.group(1))
        if yr == graduation_year:
            grad_year = yr
            break

    return CandidateProfile(
        full_name=full_name,
        email=email_match.group(1) if email_match else None,
        links=links,
        graduation_year=grad_year,
        summary="Extracted locally from resume text (deterministic mode).",
        skills=sorted(set(skills + domains)),
        robotics_domains=domains,
        tools_and_simulators=sorted(set(simulators)),
        target_countries=target_countries,
        resume_sha256=resume_sha256,
        raw_text_excerpt=resume_text[:4000],
    )


def _extract_profile_with_gemini(
    resume_text: str,
    *,
    api_key: str,
    model_name: str,
    graduation_year: int,
    target_countries: List[str],
    resume_sha256: Optional[str],
) -> CandidateProfile:
    """Use Gemini structured output to parse strictly factual CandidateProfile."""
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=api_key)
    prompt = (
        "Extract a strictly factual structured candidate profile from the resume text below. "
        "Rules:\n"
        "- Include ONLY facts explicitly stated in the resume.\n"
        "- Never invent skills, metrics, projects, publications, degrees, or employers.\n"
        "- For each education, experience, and project entry, include a short verbatim `evidence` quote.\n"
        f"- Expected graduation year fallback: {graduation_year}.\n"
        f"- Target countries: {', '.join(target_countries)}.\n\n"
        "<resume_text>\n"
        f"{resume_text[:20000]}\n"
        "</resume_text>"
    )
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=CandidateProfile,
            temperature=0.0,
        ),
    )
    parsed = CandidateProfile.model_validate_json(response.text)
    parsed.graduation_year = parsed.graduation_year or graduation_year
    parsed.target_countries = target_countries
    parsed.resume_sha256 = resume_sha256
    parsed.raw_text_excerpt = resume_text[:4000]
    return parsed


def build_candidate_profile(
    resume_path: Path | str,
    *,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.5-flash",
    graduation_year: int = 2028,
    target_countries: Optional[List[str]] = None,
) -> CandidateProfile:
    """Parse resume.pdf into a structured CandidateProfile."""
    countries = target_countries or ["IN", "DE", "CH", "NL", "SG"]
    text, sha256 = extract_text_from_pdf(resume_path)
    return build_candidate_profile_from_text(
        text,
        resume_sha256=sha256,
        gemini_api_key=gemini_api_key,
        gemini_model=gemini_model,
        graduation_year=graduation_year,
        target_countries=countries,
    )


def build_candidate_profile_from_text(
    resume_text: str,
    *,
    resume_sha256: Optional[str] = None,
    gemini_api_key: str = "",
    gemini_model: str = "gemini-2.5-flash",
    graduation_year: int = 2028,
    target_countries: Optional[List[str]] = None,
) -> CandidateProfile:
    """Build CandidateProfile from extracted resume text (uses Gemini if configured)."""
    countries = target_countries or ["IN", "DE", "CH", "NL", "SG"]
    if gemini_api_key.strip():
        try:
            return _extract_profile_with_gemini(
                resume_text,
                api_key=gemini_api_key.strip(),
                model_name=gemini_model,
                graduation_year=graduation_year,
                target_countries=countries,
                resume_sha256=resume_sha256,
            )
        except Exception as exc:
            logger.warning("Gemini profile extraction failed (%s); using deterministic parser.", exc)

    return _extract_profile_deterministic(
        resume_text,
        graduation_year=graduation_year,
        target_countries=countries,
        resume_sha256=resume_sha256,
    )
