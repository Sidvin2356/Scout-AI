"""Job verification, fetching (BS4 + Playwright fallback), and contact extraction."""

from roboscout.verification.contact_extractor import extract_job_contacts
from roboscout.verification.fetcher import FetchResult, fetch_page
from roboscout.verification.verifier import verify_job

__all__ = ["FetchResult", "extract_job_contacts", "fetch_page", "verify_job"]
