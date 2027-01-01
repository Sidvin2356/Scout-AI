"""Human-in-the-loop approval state machine with cryptographic edit invalidation."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

from roboscout.db import RoboScoutRepository
from roboscout.schemas import ApprovalDecision, DraftStatus
from roboscout.security.hashing import compute_file_sha256, compute_payload_hash

_LOCKED_STATUSES = {
    DraftStatus.SENT.value,
    DraftStatus.PENDING_SEND.value,
    DraftStatus.SEND_UNKNOWN.value,
}


class ApprovalError(ValueError):
    """Raised when an approval, edit, or state transition violates safety invariants."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def update_draft_content(
    repo: RoboScoutRepository,
    draft_id: int,
    *,
    recipient_email: str,
    subject: str,
    body: str,
    attachment_path: Optional[str | Path] = None,
) -> Dict[str, object]:
    """Save user edits to a draft. ANY change strictly invalidates prior approval."""
    clean_recipient = recipient_email.strip().lower()
    clean_subject = subject.strip()
    clean_body = body.strip()
    att_str = str(attachment_path).strip() if attachment_path else None
    if att_str == "":
        att_str = None
    att_hash = compute_file_sha256(att_str) if att_str else None
    new_hash = compute_payload_hash(
        recipient_email=clean_recipient,
        subject=clean_subject,
        body=clean_body,
        attachment_path=att_str,
        attachment_sha256=att_hash,
    )
    now = _utc_now()

    with repo.db.immediate_transaction() as conn:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise ApprovalError(f"Draft {draft_id} does not exist.")
        if row["status"] in _LOCKED_STATUSES:
            raise ApprovalError(
                f"Draft {draft_id} is locked in status '{row['status']}' and cannot be edited."
            )

        changed = (
            new_hash != row["payload_hash"]
            or clean_recipient != (row["recipient_email"] or "").lower()
            or clean_subject != (row["subject"] or "")
            or clean_body != (row["body"] or "")
            or (att_str or None) != (row["attachment_path"] or None)
        )
        if not changed:
            return {"draft_id": draft_id, "changed": False, "approval_invalidated": False, "payload_hash": new_hash}

        was_approved = row["status"] == DraftStatus.APPROVED.value or bool(row["approved_hash"])
        if was_approved:
            conn.execute(
                """
                INSERT INTO approvals (draft_id, decision, approved_hash, note, decided_at)
                VALUES (?, ?, ?, 'User edited draft; prior approval automatically invalidated.', ?)
                """,
                (draft_id, ApprovalDecision.INVALIDATED.value, row["approved_hash"], now),
            )
            conn.execute(
                """
                INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
                VALUES (?, ?, 'APPROVAL_INVALIDATED', 'Draft edited; re-approval required before send.', ?)
                """,
                (row["job_id"], draft_id, now),
            )

        conn.execute(
            """
            UPDATE email_drafts
            SET recipient_email = ?, subject = ?, body = ?,
                attachment_path = ?, attachment_sha256 = ?, payload_hash = ?,
                status = 'DRAFT', approved_hash = NULL, approved_at = NULL,
                version = version + 1, updated_at = ?
            WHERE id = ?
            """,
            (
                clean_recipient,
                clean_subject,
                clean_body,
                att_str,
                att_hash,
                new_hash,
                now,
                draft_id,
            ),
        )
        return {
            "draft_id": draft_id,
            "changed": True,
            "approval_invalidated": was_approved,
            "payload_hash": new_hash,
            "status": DraftStatus.DRAFT.value,
        }


def approve_draft(
    repo: RoboScoutRepository,
    draft_id: int,
    *,
    expected_payload_hash: str,
    note: str = "",
) -> str:
    """Explicitly approve the exact snapshot identified by expected_payload_hash."""
    now = _utc_now()
    with repo.db.immediate_transaction() as conn:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise ApprovalError(f"Draft {draft_id} does not exist.")
        if row["status"] in _LOCKED_STATUSES:
            raise ApprovalError(f"Draft {draft_id} cannot be approved from status '{row['status']}'.")
        if not row["recipient_email"].strip() or not row["subject"].strip() or not row["body"].strip():
            raise ApprovalError("Recipient, subject, and body must be non-empty before approval.")

        att_path = row["attachment_path"]
        live_att_hash = compute_file_sha256(att_path) if att_path else None
        if att_path and live_att_hash is None:
            raise ApprovalError(f"Attachment file does not exist on disk: {att_path}")

        live_hash = compute_payload_hash(
            recipient_email=row["recipient_email"],
            subject=row["subject"],
            body=row["body"],
            attachment_path=att_path,
            attachment_sha256=live_att_hash,
        )
        if live_hash != expected_payload_hash or live_hash != row["payload_hash"]:
            raise ApprovalError(
                "Draft content or attachment changed since preview; approval aborted. Refresh and review again."
            )

        conn.execute(
            """
            UPDATE email_drafts
            SET status = 'APPROVED', approved_hash = ?, approved_at = ?,
                attachment_sha256 = ?, payload_hash = ?, updated_at = ?
            WHERE id = ?
            """,
            (live_hash, now, live_att_hash, live_hash, now, draft_id),
        )
        conn.execute(
            """
            INSERT INTO approvals (draft_id, decision, approved_hash, note, decided_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (draft_id, ApprovalDecision.APPROVED.value, live_hash, note.strip(), now),
        )
        conn.execute(
            """
            INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
            VALUES (?, ?, 'DRAFT_APPROVED', ?, ?)
            """,
            (
                row["job_id"],
                draft_id,
                f"Approved exact payload hash {live_hash[:12]}... for {row['recipient_email']}",
                now,
            ),
        )
        return live_hash


def reject_draft(
    repo: RoboScoutRepository,
    draft_id: int,
    *,
    note: str = "",
) -> None:
    """Reject a draft and clear any prior approval."""
    now = _utc_now()
    with repo.db.immediate_transaction() as conn:
        row = conn.execute("SELECT * FROM email_drafts WHERE id = ?", (draft_id,)).fetchone()
        if not row:
            raise ApprovalError(f"Draft {draft_id} does not exist.")
        if row["status"] in _LOCKED_STATUSES:
            raise ApprovalError(f"Draft {draft_id} cannot be rejected from status '{row['status']}'.")

        conn.execute(
            """
            UPDATE email_drafts
            SET status = 'REJECTED', approved_hash = NULL, approved_at = NULL, updated_at = ?
            WHERE id = ?
            """,
            (now, draft_id),
        )
        conn.execute(
            """
            INSERT INTO approvals (draft_id, decision, approved_hash, note, decided_at)
            VALUES (?, ?, NULL, ?, ?)
            """,
            (draft_id, ApprovalDecision.REJECTED.value, note.strip(), now),
        )
        conn.execute(
            """
            INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
            VALUES (?, ?, 'DRAFT_REJECTED', ?, ?)
            """,
            (row["job_id"], draft_id, note.strip() or "Rejected by user.", now),
        )
