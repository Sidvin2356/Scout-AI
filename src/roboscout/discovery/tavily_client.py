"""Tavily search connector with bounded retries and URL hygiene."""

from __future__ import annotations

import logging
from typing import Any, Callable, List, Optional
from urllib.parse import urlparse

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from roboscout.schemas import ATSType, DiscoveredJob, OrgType
from roboscout.security.url_guard import UnsafeURLError, validate_public_url
from roboscout.utils.geo import detect_country_code

logger = logging.getLogger(__name__)


def _infer_ats_type(url: str) -> ATSType:
    host = (urlparse(url).hostname or "").lower()
    if "greenhouse.io" in host:
        return ATSType.GREENHOUSE
    if "lever.co" in host:
        return ATSType.LEVER
    if "ashbyhq.com" in host:
        return ATSType.ASHBY
    return ATSType.CUSTOM


def _infer_org_name(url: str, title: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    parts = [p for p in parsed.path.split("/") if p]
    if any(k in host for k in ("greenhouse.io", "lever.co", "ashbyhq.com")) and parts:
        return parts[0].replace("-", " ").title()
    if " - " in title:
        return title.split(" - ")[-1].strip()[:80]
    if " | " in title:
        return title.split(" | ")[-1].strip()[:80]
    return host.replace("www.", "")[:80]


def _infer_org_type(text: str, url: str) -> OrgType:
    lower = f"{text} {url}".lower()
    if any(k in lower for k in ("university", "institute", "eth ", "epfl", "dlr", "dfki", "tum", "delft", "nus", "ntu", "iisc", "iit", "lab", "research center", "a*star")):
        return OrgType.RESEARCH_LAB
    if any(k in lower for k in ("siemens", "bosch", "abb", "nvidia", "qualcomm", "continental", "zf ", "honeywell", "mercedes", "bmw", "hyundai", "sony")):
        return OrgType.MNC
    return OrgType.UNKNOWN


def _tavily_search_with_retry(
    client: Any,
    query: str,
    max_results: int,
    max_retries: int,
) -> dict:
    @retry(
        stop=stop_after_attempt(max(1, max_retries)),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        retry=retry_if_exception_type((TimeoutError, ConnectionError, OSError)),
        reraise=True,
    )
    def _call() -> dict:
        return client.search(query=query, max_results=max_results, search_depth="advanced")

    return _call()


def discover_via_tavily(
    queries: List[str],
    *,
    api_key: str,
    max_results_per_query: int = 8,
    max_retries: int = 3,
    client_factory: Optional[Callable[[str], Any]] = None,
    validate_dns: bool = False,
) -> List[DiscoveredJob]:
    """Run Tavily web queries and return sanitized candidate job postings."""
    if not api_key.strip():
        logger.warning("TAVILY_API_KEY not configured; skipping Tavily web discovery.")
        return []

    if client_factory is not None:
        client = client_factory(api_key.strip())
    else:
        from tavily import TavilyClient

        client = TavilyClient(api_key=api_key.strip())

    discovered: List[DiscoveredJob] = []
    for query in queries:
        try:
            response = _tavily_search_with_retry(
                client, query=query, max_results=max_results_per_query, max_retries=max_retries
            )
        except Exception as exc:
            logger.warning("Tavily query failed (%s): %s", query[:60], exc)
            continue

        for item in response.get("results", []) or []:
            url = str(item.get("url") or "").strip()
            if not url:
                continue
            try:
                safe_url = validate_public_url(url, resolve_dns=validate_dns)
            except UnsafeURLError as exc:
                logger.warning("Skipping unsafe URL from Tavily: %s (%s)", url, exc)
                continue

            title = str(item.get("title") or "Untitled Opportunity").strip()
            snippet = str(item.get("content") or "").strip()
            org_name = _infer_org_name(safe_url, title)
            discovered.append(
                DiscoveredJob(
                    title=title,
                    organization_name=org_name,
                    official_url=safe_url,
                    source_url=safe_url,
                    ats_type=_infer_ats_type(safe_url),
                    org_type=_infer_org_type(f"{title} {snippet}", safe_url),
                    country_code=detect_country_code(f"{title} {snippet} {safe_url}"),
                    snippet=snippet[:2000],
                    raw_metadata={"query": query, "score": item.get("score")},
                )
            )
    logger.info("Tavily discovery returned %d raw candidates across %d queries.", len(discovered), len(queries))
    return discovered
