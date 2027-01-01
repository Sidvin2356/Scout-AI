"""Canonical SHA-256 hashing for cryptographic approval binding."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Optional


def compute_file_sha256(file_path: Optional[str | Path]) -> Optional[str]:
    """Return lowercase hex SHA-256 for an existing file, or None if unset."""
    if not file_path:
        return None
    path = Path(file_path)
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _normalize_text(value: Optional[str]) -> str:
    if value is None:
        return ""
    return value.replace("\r\n", "\n").replace("\r", "\n").strip()


def compute_payload_hash(
    recipient_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[str | Path] = None,
    attachment_sha256: Optional[str] = None,
) -> str:
    """Compute a deterministic SHA-256 hash binding the exact outbound email payload.

    Any modification to recipient, subject, body, attachment filename, or attachment
    content changes this hash and therefore invalidates prior user approval.
    """
    attachment_name = Path(attachment_path).name if attachment_path else ""
    resolved_attachment_hash = (
        attachment_sha256 if attachment_sha256 is not None else compute_file_sha256(attachment_path)
    ) or ""

    canonical = {
        "recipient_email": _normalize_text(recipient_email).lower(),
        "subject": _normalize_text(subject),
        "body": _normalize_text(body),
        "attachment_filename": attachment_name,
        "attachment_sha256": resolved_attachment_hash.lower(),
    }
    serialized = json.dumps(canonical, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()
