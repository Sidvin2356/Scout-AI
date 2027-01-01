"""Canonical URL and org+title deduplication for discovered postings."""

from __future__ import annotations

import re
from typing import List, Set, Tuple
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from roboscout.schemas import DiscoveredJob

_TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "source",
    "gh_src",
    "lever-source",
}


def canonicalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    query_pairs = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in _TRACKING_PARAMS
    ]
    query_pairs.sort()
    path = parsed.path.rstrip("/") or "/"
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            path,
            "",
            urlencode(query_pairs),
            "",
        )
    )


def _normalize_key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def deduplicate_jobs(jobs: List[DiscoveredJob]) -> List[DiscoveredJob]:
    """Deduplicate by canonical URL and (organization, title, country)."""
    seen_urls: Set[str] = set()
    seen_org_title: Set[Tuple[str, str, str]] = set()
    unique: List[DiscoveredJob] = []

    for job in jobs:
        canon_url = canonicalize_url(job.official_url)
        org_title_key = (
            _normalize_key(job.organization_name),
            _normalize_key(job.title),
            (job.country_code or "").upper(),
        )
        if canon_url in seen_urls:
            continue
        if org_title_key[0] and org_title_key[1] and org_title_key in seen_org_title:
            continue
        seen_urls.add(canon_url)
        seen_org_title.add(org_title_key)
        unique.append(job.model_copy(update={"official_url": canon_url}))

    return unique
