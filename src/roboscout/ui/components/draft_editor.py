"""Individual email preview, editing, invalidation, approve/reject, and send controls."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from roboscout.config import Settings
from roboscout.db import RoboScoutRepository
from roboscout.sending import (
    ApprovalError,
    approve_draft,
    reject_draft,
    send_approved_draft,
    update_draft_content,
)


def render_draft_editor(
    job: Dict[str, Any],
    settings: Settings,
    repo: RoboScoutRepository,
) -> None:
    draft_id = job.get("draft_id")
    if not draft_id:
        if job.get("apply_mode") == "portal":
            st.info(
                "Portal-only role (no explicitly published recruitment email found). "
                f"Apply directly via: {job['official_url']}"
            )
        else:
            st.caption("No email draft generated yet for this opportunity.")
        return

    status = job.get("draft_status", "DRAFT")
    payload_hash = job.get("payload_hash", "")
    locked = status in ("SENT", "PENDING_SEND", "SEND_UNKNOWN")

    st.markdown("---")
    st.markdown(f"**Outreach Email Draft #{draft_id}** — Status: `{status}` | Version: `v{job.get('draft_version', 1)}`")
    st.caption(
        f"Verified email source URL: [{job.get('recipient_source_url', '')}]({job.get('recipient_source_url', '')}) | "
        f"Payload SHA-256: `{payload_hash[:16]}...`"
    )

    if not job.get("grounding_passed", 1):
        st.error(
            "Grounding check flagged issues: " + "; ".join(job.get("grounding_issues") or [])
        )

    if status == "APPROVED":
        st.success(
            f"Approved exact payload hash `{str(job.get('approved_hash') or '')[:16]}...` "
            f"at `{job.get('approved_at')}`. **Any edit below will invalidate this approval.**"
        )
    elif status == "SEND_UNKNOWN":
        st.error(
            "Previous live send had an ambiguous network error. Check your Gmail Sent folder "
            "before taking any further action to prevent duplicate emails."
        )

    with st.form(key=f"draft_form_{draft_id}"):
        recipient = st.text_input(
            "Recipient Email (must be explicitly published)",
            value=job.get("recipient_email") or "",
            disabled=locked,
        )
        subject = st.text_input(
            "Subject",
            value=job.get("subject") or "",
            disabled=locked,
        )
        body = st.text_area(
            "Body (plain text, factual resume details only)",
            value=job.get("body") or "",
            height=220,
            disabled=locked,
        )
        attachment = st.text_input(
            "Attachment Path (optional resume PDF path)",
            value=job.get("attachment_path") or "",
            disabled=locked,
        )
        save_clicked = st.form_submit_button("Save Edits (invalidates approval)", disabled=locked)

    if save_clicked:
        try:
            res = update_draft_content(
                repo,
                draft_id,
                recipient_email=recipient,
                subject=subject,
                body=body,
                attachment_path=attachment or None,
            )
            if res.get("approval_invalidated"):
                st.warning("Draft updated. Prior approval was automatically INVALIDATED — please review and re-approve.")
            elif res.get("changed"):
                st.success("Draft updated. Payload hash recomputed.")
            else:
                st.info("No changes detected.")
            st.rerun()
        except ApprovalError as exc:
            st.error(str(exc))

    # Individual Approve / Reject controls (never bulk)
    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        if st.button("Approve Exact Draft", key=f"approve_{draft_id}", disabled=locked or status == "APPROVED"):
            try:
                approve_draft(repo, draft_id, expected_payload_hash=payload_hash)
                st.success("Draft approved! Ready for individual send.")
                st.rerun()
            except ApprovalError as exc:
                st.error(str(exc))
    with c2:
        if st.button("Reject Draft", key=f"reject_{draft_id}", disabled=locked or status == "REJECTED"):
            try:
                reject_draft(repo, draft_id, note="Rejected in Review Queue")
                st.info("Draft rejected.")
                st.rerun()
            except ApprovalError as exc:
                st.error(str(exc))
    with c3:
        if status == "APPROVED":
            if settings.dry_run:
                if st.button("Simulate Send (Dry-Run)", key=f"dry_send_{draft_id}"):
                    try:
                        outcome = send_approved_draft(repo, draft_id, dry_run=True)
                        st.success(f"Dry-run simulated send complete (`{outcome.gmail_message_id}`).")
                        st.rerun()
                    except ApprovalError as exc:
                        st.error(str(exc))
            else:
                confirm = st.checkbox(
                    f"I confirm sending exact email #{draft_id} to {job.get('recipient_email')}",
                    key=f"confirm_live_{draft_id}",
                )
                if st.button("Send via Gmail OAuth", key=f"live_send_{draft_id}", disabled=not confirm):
                    try:
                        outcome = send_approved_draft(
                            repo,
                            draft_id,
                            dry_run=False,
                            explicit_live_confirmation=confirm,
                            sender_email=settings.gmail_sender_email,
                            sender_name=settings.gmail_sender_name,
                            gmail_credentials_path=settings.resolve_path(settings.gmail_credentials_path),
                            gmail_token_path=settings.resolve_path(settings.gmail_token_path),
                        )
                        if outcome.success:
                            st.success(f"Sent via Gmail! Message ID: `{outcome.gmail_message_id}`")
                        else:
                            st.error(f"Send status `{outcome.status.value}`: {outcome.error_message}")
                        st.rerun()
                    except ApprovalError as exc:
                        st.error(str(exc))
