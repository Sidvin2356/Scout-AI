"""Security utilities for hashing, sanitization, URL/SSRF safety, email verification, and log redaction."""

from roboscout.security.email_guard import extract_verified_emails, is_valid_published_email
from roboscout.security.hashing import compute_file_sha256, compute_payload_hash
from roboscout.security.redaction import SecretRedactionFilter, redact_secrets
from roboscout.security.sanitizer import (
    detect_injection_signals,
    sanitize_html_to_text,
    wrap_untrusted_content,
)
from roboscout.security.url_guard import UnsafeURLError, validate_public_url

__all__ = [
    "UnsafeURLError",
    "SecretRedactionFilter",
    "compute_file_sha256",
    "compute_payload_hash",
    "detect_injection_signals",
    "extract_verified_emails",
    "is_valid_published_email",
    "redact_secrets",
    "sanitize_html_to_text",
    "validate_public_url",
    "wrap_untrusted_content",
]
