"""Tests for HITL approval binding, edit invalidation, duplicate-send blocking, and Gmail sender."""

from __future__ import annotations

from pathlib import Path

import pytest

from roboscout.db import RoboScoutRepository, init_db
from roboscout.schemas import (
    ApplyMode,
    DiscoveredJob,
    DraftStatus,
    EligibilityStatus,
    JobStatus,
    RoleType,
    VerificationResult,
)
from roboscout.security.hashing import compute_file_sha256
from roboscout.sending import (
    ApprovalError,
    approve_draft,
    reject_draft,
    send_approved_draft,
    update_draft_content,
)


def _seed_draft(tmp_path: Path):
    db = init_db(tmp_path / "app.db")
    repo = RoboScoutRepository(db)
    resume = tmp_path / "resume.pdf"
    resume.write_bytes(b"%PDF-1.4 fake resume content")

    job = DiscoveredJob(
        title="ROS2 Intern",
        organization_name="RoboCorp",
        official_url="https://robocorp.example.de/jobs/1",
        source_url="https://robocorp.example.de/",
        country_code="DE",
    )
    ver = VerificationResult(
        official_url=job.official_url,
        final_url=job.official_url,
        status=JobStatus.ACTIVE,
        apply_mode=ApplyMode.EMAIL,
        role_type=RoleType.INTERNSHIP,
        country_code="DE",
        eligibility_2028=EligibilityStatus.ELIGIBLE,
    )
    job_id = repo.upsert_verified_job(job, ver)
    draft_id = repo.upsert_email_draft(
        job_id=job_id,
        recipient_email="hr@robocorp.example.de",
        recipient_source_url=job.official_url,
        subject="Application: ROS2 Intern",
        body="Hello RoboCorp team, I am graduating in 2028 and excited to apply for the ROS2 Intern role.",
        attachment_path=str(resume),
        attachment_sha256=compute_file_sha256(resume),
    )
    return repo, draft_id, resume


def test_send_requires_explicit_approval(tmp_path: Path) -> None:
    repo, draft_id, _ = _seed_draft(tmp_path)
    with pytest.raises(ApprovalError, match="not APPROVED"):
        send_approved_draft(repo, draft_id, dry_run=True)


def test_any_edit_or_attachment_mutation_invalidates_approval(tmp_path: Path) -> None:
    repo, draft_id, resume = _seed_draft(tmp_path)
    draft = repo.get_draft(draft_id)
    assert draft is not None

    approve_draft(repo, draft_id, expected_payload_hash=draft["payload_hash"])
    assert repo.get_draft(draft_id)["status"] == DraftStatus.APPROVED.value

    # Body edit invalidates approval
    res = update_draft_content(
        repo,
        draft_id,
        recipient_email=draft["recipient_email"],
        subject=draft["subject"],
        body=draft["body"] + " Edited line.",
        attachment_path=str(resume),
    )
    assert res["approval_invalidated"] is True
    assert repo.get_draft(draft_id)["status"] == DraftStatus.DRAFT.value

    # Re-approve, then tamper with attachment bytes on disk
    updated = repo.get_draft(draft_id)
    approve_draft(repo, draft_id, expected_payload_hash=updated["payload_hash"])
    resume.write_bytes(b"%PDF-1.4 tampered resume bytes")

    with pytest.raises(ApprovalError, match="hash no longer matches"):
        send_approved_draft(repo, draft_id, dry_run=True)
    # Tamper detection resets approval back to DRAFT
    assert repo.get_draft(draft_id)["status"] == DraftStatus.DRAFT.value


def test_dry_run_then_live_send_and_duplicate_block(tmp_path: Path) -> None:
    repo, draft_id, _ = _seed_draft(tmp_path)
    draft = repo.get_draft(draft_id)
    approve_draft(repo, draft_id, expected_payload_hash=draft["payload_hash"])

    # Dry-run never hits transport
    dry = send_approved_draft(repo, draft_id, dry_run=True)
    assert dry.success and dry.is_dry_run and dry.status == DraftStatus.DRY_RUN_SENT

    # Live send requires explicit approval again + confirmation checkbox
    approve_draft(repo, draft_id, expected_payload_hash=draft["payload_hash"])
    with pytest.raises(ApprovalError, match="explicit_live_confirmation"):
        send_approved_draft(repo, draft_id, dry_run=False, explicit_live_confirmation=False)

    calls = []

    def fake_transport(to: str, subj: str, body: str, raw_b64: str):
        calls.append((to, subj, len(raw_b64)))
        return "msg-123", "thr-456"

    live = send_approved_draft(
        repo,
        draft_id,
        dry_run=False,
        explicit_live_confirmation=True,
        sender_email="student@uni.edu",
        transport=fake_transport,
    )
    assert live.success and live.status == DraftStatus.SENT and live.gmail_message_id == "msg-123"
    assert len(calls) == 1

    # Duplicate live send is strictly blocked
    with pytest.raises(ApprovalError, match="Duplicate send blocked"):
        send_approved_draft(
            repo,
            draft_id,
            dry_run=False,
            explicit_live_confirmation=True,
            transport=fake_transport,
        )
    assert len(calls) == 1


def test_ambiguous_network_error_marks_send_unknown_no_retry(tmp_path: Path) -> None:
    repo, draft_id, _ = _seed_draft(tmp_path)
    draft = repo.get_draft(draft_id)
    approve_draft(repo, draft_id, expected_payload_hash=draft["payload_hash"])

    def flaky_transport(to: str, subj: str, body: str, raw_b64: str):
        raise TimeoutError("Socket timed out after sending request body")

    outcome = send_approved_draft(
        repo,
        draft_id,
        dry_run=False,
        explicit_live_confirmation=True,
        transport=flaky_transport,
    )
    assert not outcome.success
    assert outcome.status == DraftStatus.SEND_UNKNOWN
    # Locked against duplicate retry
    with pytest.raises(ApprovalError, match="SEND_UNKNOWN"):
        send_approved_draft(
            repo,
            draft_id,
            dry_run=False,
            explicit_live_confirmation=True,
            transport=flaky_transport,
        )


def test_reject_clears_approval(tmp_path: Path) -> None:
    repo, draft_id, _ = _seed_draft(tmp_path)
    draft = repo.get_draft(draft_id)
    approve_draft(repo, draft_id, expected_payload_hash=draft["payload_hash"])
    reject_draft(repo, draft_id, note="Not a fit")
    updated = repo.get_draft(draft_id)
    assert updated["status"] == DraftStatus.REJECTED.value
    assert updated["approved_hash"] is None
