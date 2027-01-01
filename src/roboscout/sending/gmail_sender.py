"""Deterministic, hash-verified, idempotent Gmail sender backend.

SECURITY INVARIANTS:
- NEVER invoked by LangGraph, AI agents, or schedulers.
- Re-verifies exact SHA-256 payload hash (recipient, subject, body, attachment bytes)
  inside a SQLite `BEGIN IMMEDIATE` transaction right before sending.
- Blocks duplicate live sends via both state checks and DB unique indexes.
- Ambiguous network failures transition to `SEND_UNKNOWN` (never blind-retried).
"""

from __future__ import annotations

import base64
import logging
import mimetypes
import sqlite3
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path
from typing import Callable, Optional, Tuple

from roboscout.db import RoboScoutRepository
from roboscout.schemas import ApprovalDecision, DraftStatus, SendOutcome
from roboscout.security.hashing import compute_file_sha256, compute_payload_hash
from roboscout.sending.approval_service import ApprovalError

logger = logging.getLogger(__name__)

# Callable signature: (recipient, subject, body, raw_b64_message) -> (message_id, thread_id)
GmailTransport = Callable[[str, str, str, str], Tuple[Optional[str], Optional[str]]]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def build_raw_mime_message(
    *,
    recipient_email: str,
    subject: str,
    body: str,
    sender_email: str = "",
    sender_name: str = "",
    attachment_path: Optional[str | Path] = None,
) -> str:
    """Build RFC 2822 MIME message encoded as URL-safe base64 for Gmail API."""
    msg = EmailMessage()
    if sender_email and sender_name:
        msg["From"] = f"{sender_name} <{sender_email}>"
    elif sender_email:
        msg["From"] = sender_email
    msg["To"] = recipient_email
    msg["Subject"] = subject
    msg.set_content(body)

    if attachment_path:
        path = Path(attachment_path)
        if not path.is_file():
            raise ApprovalError(f"Attachment file missing: {path}")
        mime_type, _ = mimetypes.guess_type(path.name)
        maintype, subtype = (mime_type or "application/pdf").split("/", 1)
        msg.add_attachment(
            path.read_bytes(),
            maintype=maintype,
            subtype=subtype,
            filename=path.name,
        )

    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def _default_gmail_transport(credentials_path: Path, token_path: Path) -> GmailTransport:
    from roboscout.sending.gmail_auth import build_gmail_service

    def _send(_recipient: str, _subject: str, _body: str, raw_b64: str) -> Tuple[Optional[str], Optional[str]]:
        service = build_gmail_service(credentials_path, token_path)
        response = service.users().messages().send(userId="me", body={"raw": raw_b64}).execute()
        return response.get("id"), response.get("threadId")

    return _send


def _is_definitive_pre_send_error(exc: Exception) -> bool:
    """Return True only when the error clearly indicates Gmail rejected the request before sending."""
    status = getattr(getattr(exc, "resp", None), "status", None)
    if isinstance(status, int) and status in (400, 401, 403, 404, 413, 429):
        return True
    return isinstance(exc, (FileNotFoundError, PermissionError, ValueError, ApprovalError))


def send_approved_draft(
    repo: RoboScoutRepository,
    draft_id: int,
    *,
    dry_run: bool = True,
    explicit_live_confirmation: bool = False,
    sender_email: str = "",
    sender_name: str = "",
    gmail_credentials_path: Optional[Path | str] = None,
    gmail_token_path: Optional[Path | str] = None,
    transport: Optional[GmailTransport] = None,
) -> SendOutcome:
    """Deterministically send (or dry-run) an explicitly approved email draft."""
    if not dry_run and not explicit_live_confirmation:
        raise ApprovalError(
            "Live Gmail send blocked: explicit_live_confirmation must be True."
        )

    now = _utc_now()
    attempt_id: Optional[int] = None
    live_hash = ""
    recipient = ""
    subject = ""
    body = ""
    attachment_path: Optional[str] = None
    job_id = 0

    tampered_error: Optional[str] = None
    # Phase A: Acquire exclusive DB lock, verify approval + hash + duplicate guard, record PENDING_SEND
    with repo.db.immediate_transaction() as conn:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise ApprovalError(f"Draft {draft_id} does not exist.")

        job_id = int(row["job_id"])
        recipient = str(row["recipient_email"]).strip().lower()
        subject = str(row["subject"]).strip()
        body = str(row["body"]).strip()
        attachment_path = row["attachment_path"] or None

        if row["status"] == DraftStatus.SENT.value:
            raise ApprovalError("Duplicate send blocked: this draft has already been SENT.")
        if row["status"] in (DraftStatus.PENDING_SEND.value, DraftStatus.SEND_UNKNOWN.value):
            raise ApprovalError(
                f"Duplicate send blocked: draft is in '{row['status']}' state. Verify Gmail Sent mail first."
            )
        if row["status"] != DraftStatus.APPROVED.value or not row["approved_hash"]:
            raise ApprovalError(
                f"Send blocked: draft status is '{row['status']}', not APPROVED."
            )

        att_hash = compute_file_sha256(attachment_path) if attachment_path else None
        if attachment_path and att_hash is None:
            raise ApprovalError(f"Send blocked: attachment file missing ({attachment_path}).")

        live_hash = compute_payload_hash(
            recipient_email=recipient,
            subject=subject,
            body=body,
            attachment_path=attachment_path,
            attachment_sha256=att_hash,
        )
        if live_hash != row["approved_hash"] or live_hash != row["payload_hash"]:
            # Automatically invalidate tampered/stale approval (commit before raising).
            conn.execute(
                """
                UPDATE email_drafts
                SET status = 'DRAFT', approved_hash = NULL, approved_at = NULL,
                    payload_hash = ?, attachment_sha256 = ?, updated_at = ?
                WHERE id = ?
                """,
                (live_hash, att_hash, now, draft_id),
            )
            conn.execute(
                """
                INSERT INTO approvals (draft_id, decision, approved_hash, note, decided_at)
                VALUES (?, ?, ?, 'Hash mismatch detected at send time; approval invalidated.', ?)
                """,
                (draft_id, ApprovalDecision.INVALIDATED.value, row["approved_hash"], now),
            )
            conn.execute(
                """
                INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
                VALUES (?, ?, 'APPROVAL_INVALIDATED', 'Hash mismatch detected at send time.', ?)
                """,
                (job_id, draft_id, now),
            )
            tampered_error = (
                "Send blocked: payload or attachment hash no longer matches approved snapshot. Approval invalidated."
            )
        else:
            # Duplicate guard for live sends
            if not dry_run:
                dup = conn.execute(
                    """
                    SELECT id, status FROM send_attempts
                    WHERE is_dry_run = 0
                      AND ((job_id = ? AND lower(recipient_email) = ?) OR (payload_hash = ? AND status = 'SENT'))
                      AND status IN ('PENDING_SEND', 'SENT', 'SEND_UNKNOWN')
                    LIMIT 1
                    """,
                    (job_id, recipient, live_hash),
                ).fetchone()
                if dup:
                    raise ApprovalError(
                        f"Duplicate send blocked: existing live send attempt #{dup['id']} has status '{dup['status']}'."
                    )

            if dry_run:
                cur = conn.execute(
                    """
                    INSERT INTO send_attempts (
                        draft_id, job_id, recipient_email, payload_hash, is_dry_run,
                        status, gmail_message_id, attempted_at
                    ) VALUES (?, ?, ?, ?, 1, 'DRY_RUN_SENT', ?, ?)
                    """,
                    (draft_id, job_id, recipient, live_hash, f"dry-run-{live_hash[:12]}", now),
                )
                conn.execute(
                    "UPDATE email_drafts SET status = 'DRY_RUN_SENT', updated_at = ? WHERE id = ?",
                    (now, draft_id),
                )
                conn.execute(
                    """
                    INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
                    VALUES (?, ?, 'DRY_RUN_SENT', ?, ?)
                    """,
                    (
                        job_id,
                        draft_id,
                        f"[DRY-RUN] Simulated send to {recipient} (hash {live_hash[:12]}...)",
                        now,
                    ),
                )
                logger.info("[DRY-RUN] Simulated send draft=%d to=%s hash=%s", draft_id, recipient, live_hash[:12])
                return SendOutcome(
                    success=True,
                    status=DraftStatus.DRY_RUN_SENT,
                    is_dry_run=True,
                    gmail_message_id=f"dry-run-{live_hash[:12]}",
                    payload_hash=live_hash,
                )

            # Live send reservation
            try:
                cur = conn.execute(
                    """
                    INSERT INTO send_attempts (
                        draft_id, job_id, recipient_email, payload_hash, is_dry_run,
                        status, attempted_at
                    ) VALUES (?, ?, ?, ?, 0, 'PENDING_SEND', ?)
                    """,
                    (draft_id, job_id, recipient, live_hash, now),
                )
                attempt_id = int(cur.lastrowid)
            except sqlite3.IntegrityError as exc:
                raise ApprovalError(f"Duplicate send blocked by database constraint: {exc}") from exc

            conn.execute(
                "UPDATE email_drafts SET status = 'PENDING_SEND', updated_at = ? WHERE id = ?",
                (now, draft_id),
            )

    if tampered_error is not None:
        raise ApprovalError(tampered_error)

    # Phase B: External Gmail API call (outside DB lock)
    try:
        raw_b64 = build_raw_mime_message(
            recipient_email=recipient,
            subject=subject,
            body=body,
            sender_email=sender_email,
            sender_name=sender_name,
            attachment_path=attachment_path,
        )
        sender_fn = transport or _default_gmail_transport(
            Path(gmail_credentials_path or "secrets/credentials.json"),
            Path(gmail_token_path or "secrets/token.json"),
        )
        msg_id, thread_id = sender_fn(recipient, subject, body, raw_b64)
    except Exception as exc:
        err_text = str(exc)[:500]
        is_definitive = _is_definitive_pre_send_error(exc)
        final_status = DraftStatus.FAILED if is_definitive else DraftStatus.SEND_UNKNOWN
        event = "SEND_FAILED" if is_definitive else "SEND_UNKNOWN"
        with repo.db.immediate_transaction() as conn:
            conn.execute(
                "UPDATE send_attempts SET status = ?, error_message = ? WHERE id = ?",
                (final_status.value, err_text, attempt_id),
            )
            conn.execute(
                "UPDATE email_drafts SET status = ?, updated_at = ? WHERE id = ?",
                (final_status.value, _utc_now(), draft_id),
            )
            conn.execute(
                """
                INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (job_id, draft_id, event, f"Error sending to {recipient}: {err_text}", _utc_now()),
            )
        logger.error("Send %s for draft=%d: %s", final_status.value, draft_id, err_text)
        return SendOutcome(
            success=False,
            status=final_status,
            is_dry_run=False,
            error_message=err_text,
            payload_hash=live_hash,
        )

    # Phase C: Commit SENT outcome
    with repo.db.immediate_transaction() as conn:
        conn.execute(
            """
            UPDATE send_attempts
            SET status = 'SENT', gmail_message_id = ?, thread_id = ?
            WHERE id = ?
            """,
            (msg_id, thread_id, attempt_id),
        )
        conn.execute(
            "UPDATE email_drafts SET status = 'SENT', updated_at = ? WHERE id = ?",
            (_utc_now(), draft_id),
        )
        conn.execute(
            """
            INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
            VALUES (?, ?, 'EMAIL_SENT', ?, ?)
            """,
            (
                job_id,
                draft_id,
                f"Sent via Gmail API to {recipient} (msg_id={msg_id}, hash={live_hash[:12]}...)",
                _utc_now(),
            ),
        )
    logger.info("Sent email draft=%d to=%s gmail_id=%s", draft_id, recipient, msg_id)
    return SendOutcome(
        success=True,
        status=DraftStatus.SENT,
        is_dry_run=False,
        gmail_message_id=msg_id,
        thread_id=thread_id,
        payload_hash=live_hash,
    )
