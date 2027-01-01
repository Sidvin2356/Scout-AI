"""Deterministic approval lifecycle and Gmail OAuth sender backend (zero LLM calls)."""

from roboscout.sending.approval_service import (
    ApprovalError,
    approve_draft,
    reject_draft,
    update_draft_content,
)
from roboscout.sending.gmail_auth import GMAIL_SEND_SCOPE, load_gmail_credentials
from roboscout.sending.gmail_sender import send_approved_draft

__all__ = [
    "ApprovalError",
    "GMAIL_SEND_SCOPE",
    "approve_draft",
    "load_gmail_credentials",
    "reject_draft",
    "send_approved_draft",
    "update_draft_content",
]
