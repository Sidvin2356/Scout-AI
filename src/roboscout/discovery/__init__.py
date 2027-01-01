"""Career opportunity discovery across Tavily and public ATS boards."""

from roboscout.discovery.ats_ashby import fetch_ashby_jobs
from roboscout.discovery.ats_greenhouse import fetch_greenhouse_jobs
from roboscout.discovery.ats_lever import fetch_lever_jobs
from roboscout.discovery.dedupe import deduplicate_jobs
from roboscout.discovery.queries import build_discovery_queries
from roboscout.discovery.tavily_client import discover_via_tavily

__all__ = [
    "build_discovery_queries",
    "deduplicate_jobs",
    "discover_via_tavily",
    "fetch_ashby_jobs",
    "fetch_greenhouse_jobs",
    "fetch_lever_jobs",
]
