"""Public Greenhouse Job Board API connector."""

from __future__ import annotations

import logging
from typing import List, Optional

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from roboscout.schemas import ATSType, DiscoveredJob, OrgType
from roboscout.security.sanitizer import sanitize_html_to_text
from roboscout.utils.geo import detect_country_code, detect_domains

logger = logging.getLogger(__name__)

GREENHOUSE_API_TEMPLATE = "https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true"


def fetch_greenhouse_jobs(
    board_slug: str,
    *,
    organization_name: Optional[str] = None,
    org_type: OrgType = OrgType.UNKNOWN,
    target_countries: Optional[List[str]] = None,
    timeout: float = 20.0,
    max_retries: int = 3,
    client: Optional[httpx.Client] = None,
    robotics_filter: bool = True,
) -> List[DiscoveredJob]:
    """Fetch active postings from a public Greenhouse job board."""
    url = GREENHOUSE_API_TEMPLATE.format(board=board_slug.strip())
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
            logger.info("Greenhouse board not found (404): %s", board_slug)
            return []
        resp.raise_for_status()
        payload = resp.json()
    except Exception as exc:
        logger.warning("Greenhouse fetch failed for %s: %s", board_slug, exc)
        return []

    results: List[DiscoveredJob] = []
    org_label = organization_name or board_slug.replace("-", " ").title()
    for job in payload.get("jobs", []) or []:
        title = str(job.get("title") or "").strip()
        abs_url = str(job.get("absolute_url") or "").strip()
        if not title or not abs_url:
            continue
        loc = str((job.get("location") or {}).get("name") or "").strip()
        raw_html = str(job.get("content") or "")
        desc_text = sanitize_html_to_text(raw_html)
        country = detect_country_code(f"{loc} {title} {desc_text[:800]}")
        if allowed and country not in allowed:
            if not (country is None and "remote" in loc.lower()):
                continue
        if robotics_filter and not detect_domains(f"{title} {desc_text[:1500]}"):
            continue

        results.append(
            DiscoveredJob(
                title=title,
                organization_name=org_label,
                official_url=abs_url,
                source_url=url,
                ats_type=ATSType.GREENHOUSE,
                ats_board_slug=board_slug,
                org_type=org_type,
                location_raw=loc,
                country_code=country,
                snippet=desc_text[:1200],
                raw_description=raw_html,
                published_at=str(job.get("updated_at") or "") or None,
                raw_metadata={"ats_job_id": job.get("id")},
            )
        )
    return results
