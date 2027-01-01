"""Candidate profile ingestion from local resume.pdf."""

from roboscout.ingestion.pdf_parser import extract_text_from_pdf
from roboscout.ingestion.profile_builder import build_candidate_profile

__all__ = ["build_candidate_profile", "extract_text_from_pdf"]
