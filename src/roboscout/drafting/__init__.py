"""Fact-grounded email drafting and claim verification."""

from roboscout.drafting.drafter import draft_application_email
from roboscout.drafting.grounding_check import verify_draft_grounding

__all__ = ["draft_application_email", "verify_draft_grounding"]
