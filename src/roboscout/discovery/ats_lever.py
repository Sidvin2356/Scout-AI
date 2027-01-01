"""Public Lever Postings API connector."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List, Optional

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from roboscout.schemas import ATSType, DiscoveredJob, OrgType
from roboscout.security.sanitizer import sanitize_html_to_text
from roboscout.utils.geo import detect_country_code, detect_domains

logger = logging.getLogger(__name__)

LEVER_API_TEMPLATE = "https://api.lever.co/v0/postings/{company}?mode=json"


def _ms_to_iso(value: object) -> Optional[str]:
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value / 1000.0, tz=timezone.utc).isoformat()
    return None


def fetch_lever_jobs(
    company_slug: str,
    *,
    organization_name: Optional[str] = None,
    org_type: OrgType = OrgType.UNKNOWN,
    target_countries: Optional[List[str]] = None,
    timeout: float = 20.0,
    max_retries: int = 3,
    client: Optional[httpx.Client] = None,
    robotics_filter: bool = True,
) -> List[DiscoveredJob]:
    """Fetch active postings from a public Lever board."""
    url = LEVER_API_TEMPLATE.format(company=company_slug.strip())
    allowed = {c.upper() for c in target_countries} if target_countries else None

    @retry(
        stop=stop_after_attempt(max(1, max_retries)),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type((httpx.TimeoutException, httpx.NetworkError)),
        reraise=True,
    )
    def _get(c: httpx.Client) -> httpx.Response:
        return c.get(url, timeout=timeout, follow_redirects=True)

    try:
        if client is not None:
            resp = _get(client)
        else:
            with httpx.Client(headers={"User-Agent": "RoboScoutAI/0.1 (+career-discovery)"}) as local:
                resp = _get(local)
        if resp.status_code == 404:
            logger.info("Lever board not found (404): %s", company_slug)
            return []
        resp.raise_for_status()
        postings = resp.json()
    except Exception as exc:
        logger.warning("Lever fetch failed for %s: %s", company_slug, exc)
        return []

    if not isinstance(postings, list):
        return []

    results: List[DiscoveredJob] = []
    org_label = organization_name or company_slug.replace("-", " ").title()
    for job in postings:
        title = str(job.get("text") or "").strip()
        hosted_url = str(job.get("hostedUrl") or "").strip()
        if not title or not hosted_url:
            continue
        cats = job.get("categories") or {}
        loc = str(cats.get("location") or "").strip()
        raw_parts = [
            str(job.get("description") or ""),
            str(job.get("descriptionPlain") or ""),
            str(job.get("additional") or ""),
        ]
        for lst in job.get("lists") or []:
            raw_parts.append(f"{lst.get('text', '')}\n{lst.get('content', '')}")
        raw_desc = "\n".join(p for p in raw_parts if p)
        desc_text = sanitize_html_to_text(raw_desc)
        country = detect_country_code(f"{loc} {cats.get('allLocations', '')} {title} {desc_text[:800]}")
        if allowed and country not in allowed:
            if not (country is None and "remote" in loc.lower()):
                continue
        if robotics_filter and not detect_domains(f"{title} {desc_text[:1500]}"):
            continue

        results.append(
            DiscoveredJob(
                title=title,
                organization_name=org_label,
                official_url=hosted_url,
                source_url=url,
                ats_type=ATSType.LEVER,
                ats_board_slug=company_slug,
                org_type=org_type,
                location_raw=loc,
                country_code=country,
                snippet=desc_text[:1200],
                raw_description=raw_desc,
                published_at=_ms_to_iso(job.get("createdAt")),
                raw_metadata={"ats_job_id": job.get("id"), "commitment": cats.get("commitment")},
            )
        )
    return results
