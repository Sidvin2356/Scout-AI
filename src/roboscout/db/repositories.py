"""Typed SQLite repository operations for RoboScout AI."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from roboscout.db.connection import DatabaseManager
from roboscout.schemas import (
    ApprovalDecision,
    CandidateProfile,
    DiscoveredJob,
    DraftStatus,
    MatchBreakdown,
    VerificationResult,
)
from roboscout.security.hashing import compute_payload_hash


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class RoboScoutRepository:
    """Data access layer for profiles, runs, jobs, matches, drafts, approvals, and sends."""

    def __init__(self, db: DatabaseManager) -> None:
        self.db = db

    # ── Candidate Profiles ──────────────────────────────────────────────────

    def save_candidate_profile(self, profile: CandidateProfile) -> int:
        now = _utc_now()
        payload = profile.model_dump_json()
        with self.db.immediate_transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO candidate_profiles (
                    full_name, email, graduation_year, resume_sha256, profile_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    profile.full_name,
                    profile.email,
                    profile.graduation_year,
                    profile.resume_sha256,
                    payload,
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def get_latest_candidate_profile(self) -> Optional[Tuple[int, CandidateProfile]]:
        with self.db.session() as conn:
            row = conn.execute(
                "SELECT id, profile_json FROM candidate_profiles ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if not row:
            return None
        return int(row["id"]), CandidateProfile.model_validate_json(row["profile_json"])

    # ── Discovery Runs ──────────────────────────────────────────────────────

    def start_discovery_run(self, trigger_source: str = "manual") -> int:
        with self.db.immediate_transaction() as conn:
            cur = conn.execute(
                "INSERT INTO discovery_runs (trigger_source, status, started_at) VALUES (?, 'running', ?)",
                (trigger_source, _utc_now()),
            )
            return int(cur.lastrowid)

    def finish_discovery_run(
        self,
        run_id: int,
        *,
        status: str,
        jobs_discovered: int = 0,
        jobs_verified: int = 0,
        jobs_matched: int = 0,
        drafts_created: int = 0,
        error_message: Optional[str] = None,
    ) -> None:
        with self.db.immediate_transaction() as conn:
            conn.execute(
                """
                UPDATE discovery_runs
                SET status = ?, jobs_discovered = ?, jobs_verified = ?,
                    jobs_matched = ?, drafts_created = ?, error_message = ?, finished_at = ?
                WHERE id = ?
                """,
                (
                    status,
                    jobs_discovered,
                    jobs_verified,
                    jobs_matched,
                    drafts_created,
                    error_message,
                    _utc_now(),
                    run_id,
                ),
            )

    def list_discovery_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute(
                "SELECT * FROM discovery_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]

    # ── Organizations & Jobs ────────────────────────────────────────────────

    def upsert_organization(
        self,
        conn: sqlite3.Connection,
        name: str,
        org_type: str = "unknown",
        country_code: Optional[str] = None,
        ats_type: str = "custom",
        ats_board_slug: Optional[str] = None,
        careers_url: Optional[str] = None,
    ) -> int:
        clean_name = name.strip() or "Unknown Organization"
        conn.execute(
            """
            INSERT INTO organizations (name, org_type, country_code, ats_type, ats_board_slug, careers_url)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                org_type = CASE WHEN excluded.org_type != 'unknown' THEN excluded.org_type ELSE organizations.org_type END,
                country_code = COALESCE(excluded.country_code, organizations.country_code),
                ats_type = CASE WHEN excluded.ats_type != 'custom' THEN excluded.ats_type ELSE organizations.ats_type END,
                ats_board_slug = COALESCE(excluded.ats_board_slug, organizations.ats_board_slug),
                careers_url = COALESCE(excluded.careers_url, organizations.careers_url)
            """,
            (clean_name, org_type, country_code, ats_type, ats_board_slug, careers_url),
        )
        row = conn.execute("SELECT id FROM organizations WHERE name = ?", (clean_name,)).fetchone()
        return int(row["id"])

    def upsert_verified_job(
        self,
        discovered: DiscoveredJob,
        verification: VerificationResult,
        discovery_run_id: Optional[int] = None,
        injection_signals: Optional[List[str]] = None,
    ) -> int:
        now = _utc_now()
        signals_json = json.dumps(injection_signals or [])
        with self.db.immediate_transaction() as conn:
            org_id = self.upsert_organization(
                conn,
                name=discovered.organization_name,
                org_type=discovered.org_type.value,
                country_code=verification.country_code or discovered.country_code,
                ats_type=discovered.ats_type.value,
                ats_board_slug=discovered.ats_board_slug,
                careers_url=discovered.source_url,
            )
            conn.execute(
                """
                INSERT INTO jobs (
                    org_id, discovery_run_id, title, role_type, location_raw, country_code,
                    work_mode, official_url, final_url, apply_mode, status, eligibility_2028,
                    eligibility_notes, application_instructions, description_sanitized,
                    fetch_method, verification_notes, injection_signals_json, published_at,
                    verified_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(official_url) DO UPDATE SET
                    discovery_run_id = COALESCE(excluded.discovery_run_id, jobs.discovery_run_id),
                    title = excluded.title,
                    role_type = excluded.role_type,
                    location_raw = excluded.location_raw,
                    country_code = COALESCE(excluded.country_code, jobs.country_code),
                    work_mode = excluded.work_mode,
                    final_url = excluded.final_url,
                    apply_mode = excluded.apply_mode,
                    status = excluded.status,
                    eligibility_2028 = excluded.eligibility_2028,
                    eligibility_notes = excluded.eligibility_notes,
                    application_instructions = excluded.application_instructions,
                    description_sanitized = excluded.description_sanitized,
                    fetch_method = excluded.fetch_method,
                    verification_notes = excluded.verification_notes,
                    injection_signals_json = excluded.injection_signals_json,
                    verified_at = excluded.verified_at,
                    updated_at = excluded.updated_at
                """,
                (
                    org_id,
                    discovery_run_id,
                    discovered.title,
                    verification.role_type.value,
                    verification.location_raw or discovered.location_raw,
                    verification.country_code or discovered.country_code,
                    verification.work_mode,
                    discovered.official_url,
                    verification.final_url,
                    verification.apply_mode.value,
                    verification.status.value,
                    verification.eligibility_2028.value,
                    verification.eligibility_notes,
                    verification.application_instructions,
                    verification.sanitized_description,
                    verification.fetch_method,
                    verification.verification_notes,
                    signals_json,
                    discovered.published_at,
                    now,
                    now,
                    now,
                ),
            )
            job_row = conn.execute(
                "SELECT id FROM jobs WHERE official_url = ?", (discovered.official_url,)
            ).fetchone()
            job_id = int(job_row["id"])

            # Always record primary source URL
            conn.execute(
                """
                INSERT OR IGNORE INTO job_sources (job_id, source_url, published_email, source_kind, fetched_at)
                VALUES (?, ?, NULL, ?, ?)
                """,
                (
                    job_id,
                    verification.final_url or discovered.official_url,
                    "ats_api" if verification.fetch_method == "ats_api" else "posting",
                    now,
                ),
            )

            # Record explicitly published recruitment emails with source proof
            for contact in verification.verified_emails:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO job_sources (
                        job_id, source_url, published_email, email_evidence_snippet,
                        extraction_method, source_kind, fetched_at
                    ) VALUES (?, ?, ?, ?, ?, 'posting', ?)
                    """,
                    (
                        job_id,
                        contact.source_url,
                        contact.email.lower(),
                        contact.evidence_snippet,
                        contact.extraction_method,
                        now,
                    ),
                )
            return job_id

    def get_job(self, job_id: int) -> Optional[Dict[str, Any]]:
        with self.db.session() as conn:
            row = conn.execute(
                """
                SELECT j.*, o.name AS organization_name, o.org_type, o.ats_type
                FROM jobs j
                JOIN organizations o ON o.id = j.org_id
                WHERE j.id = ?
                """,
                (job_id,),
            ).fetchone()
            if not row:
                return None
            data = dict(row)
            sources = conn.execute(
                "SELECT * FROM job_sources WHERE job_id = ? ORDER BY id ASC", (job_id,)
            ).fetchall()
            data["sources"] = [dict(s) for s in sources]
            data["verified_emails"] = [
                {
                    "email": s["published_email"],
                    "source_url": s["source_url"],
                    "evidence_snippet": s["email_evidence_snippet"],
                    "extraction_method": s["extraction_method"],
                }
                for s in sources
                if s["published_email"]
            ]
            return data

    def save_match_score(self, job_id: int, profile_id: int, breakdown: MatchBreakdown) -> None:
        with self.db.immediate_transaction() as conn:
            conn.execute(
                """
                INSERT INTO match_scores (
                    job_id, profile_id, total_score, skill_score, role_score,
                    eligibility_score, location_score, breakdown_json, scored_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id, profile_id) DO UPDATE SET
                    total_score = excluded.total_score,
                    skill_score = excluded.skill_score,
                    role_score = excluded.role_score,
                    eligibility_score = excluded.eligibility_score,
                    location_score = excluded.location_score,
                    breakdown_json = excluded.breakdown_json,
                    scored_at = excluded.scored_at
                """,
                (
                    job_id,
                    profile_id,
                    breakdown.total_score,
                    breakdown.skill_score,
                    breakdown.role_score,
                    breakdown.eligibility_score,
                    breakdown.location_score,
                    breakdown.model_dump_json(),
                    _utc_now(),
                ),
            )

    def list_jobs_with_details(
        self,
        *,
        countries: Optional[List[str]] = None,
        org_types: Optional[List[str]] = None,
        statuses: Optional[List[str]] = None,
        apply_modes: Optional[List[str]] = None,
        min_score: int = 0,
        search_query: str = "",
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        clauses = ["1=1"]
        params: List[Any] = []

        if countries:
            placeholders = ",".join("?" for _ in countries)
            clauses.append(f"j.country_code IN ({placeholders})")
            params.extend(countries)
        if org_types:
            placeholders = ",".join("?" for _ in org_types)
            clauses.append(f"o.org_type IN ({placeholders})")
            params.extend(org_types)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"j.status IN ({placeholders})")
            params.extend(statuses)
        if apply_modes:
            placeholders = ",".join("?" for _ in apply_modes)
            clauses.append(f"j.apply_mode IN ({placeholders})")
            params.extend(apply_modes)
        if min_score > 0:
            clauses.append("COALESCE(ms.total_score, 0) >= ?")
            params.append(min_score)
        if search_query.strip():
            like = f"%{search_query.strip()}%"
            clauses.append("(j.title LIKE ? OR o.name LIKE ? OR j.description_sanitized LIKE ?)")
            params.extend([like, like, like])

        params.append(limit)
        sql = f"""
            SELECT
                j.*,
                o.name AS organization_name,
                o.org_type,
                o.ats_type,
                ms.total_score,
                ms.skill_score,
                ms.role_score,
                ms.eligibility_score,
                ms.location_score,
                ms.breakdown_json,
                d.id AS draft_id,
                d.recipient_email,
                d.recipient_source_url,
                d.subject,
                d.body,
                d.attachment_path,
                d.attachment_sha256,
                d.payload_hash,
                d.status AS draft_status,
                d.approved_hash,
                d.approved_at,
                d.grounding_passed,
                d.grounding_issues_json,
                d.version AS draft_version
            FROM jobs j
            JOIN organizations o ON o.id = j.org_id
            LEFT JOIN match_scores ms ON ms.id = (
                SELECT id FROM match_scores WHERE job_id = j.id ORDER BY scored_at DESC, id DESC LIMIT 1
            )
            LEFT JOIN email_drafts d ON d.job_id = j.id
            WHERE {" AND ".join(clauses)}
            ORDER BY COALESCE(ms.total_score, -1) DESC, j.updated_at DESC
            LIMIT ?
        """
        with self.db.session() as conn:
            rows = conn.execute(sql, params).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["breakdown"] = json.loads(item["breakdown_json"]) if item.get("breakdown_json") else None
                item["grounding_issues"] = (
                    json.loads(item["grounding_issues_json"]) if item.get("grounding_issues_json") else []
                )
                item["injection_signals"] = (
                    json.loads(item["injection_signals_json"]) if item.get("injection_signals_json") else []
                )
                results.append(item)
            return results

    # ── Email Drafts ────────────────────────────────────────────────────────

    def upsert_email_draft(
        self,
        *,
        job_id: int,
        recipient_email: str,
        recipient_source_url: str,
        subject: str,
        body: str,
        attachment_path: Optional[str] = None,
        attachment_sha256: Optional[str] = None,
        grounding_passed: bool = True,
        grounding_issues: Optional[List[str]] = None,
    ) -> int:
        """Create or update a draft. Never overwrites a SENT/PENDING_SEND/SEND_UNKNOWN draft."""
        payload_hash = compute_payload_hash(
            recipient_email=recipient_email,
            subject=subject,
            body=body,
            attachment_path=attachment_path,
            attachment_sha256=attachment_sha256,
        )
        now = _utc_now()
        issues_json = json.dumps(grounding_issues or [])

        with self.db.immediate_transaction() as conn:
            existing = conn.execute(
                "SELECT id, status, payload_hash, approved_hash FROM email_drafts WHERE job_id = ?",
                (job_id,),
            ).fetchone()

            if existing:
                if existing["status"] in ("SENT", "PENDING_SEND", "SEND_UNKNOWN"):
                    return int(existing["id"])
                if existing["payload_hash"] == payload_hash:
                    return int(existing["id"])
                # Any content change invalidates prior approval.
                if existing["status"] == DraftStatus.APPROVED.value or existing["approved_hash"]:
                    conn.execute(
                        """
                        INSERT INTO approvals (draft_id, decision, approved_hash, note, decided_at)
                        VALUES (?, ?, ?, 'Draft content updated by pipeline; approval invalidated.', ?)
                        """,
                        (
                            existing["id"],
                            ApprovalDecision.INVALIDATED.value,
                            existing["approved_hash"],
                            now,
                        ),
                    )
                conn.execute(
                    """
                    UPDATE email_drafts
                    SET recipient_email = ?, recipient_source_url = ?, subject = ?, body = ?,
                        attachment_path = ?, attachment_sha256 = ?, payload_hash = ?,
                        status = 'DRAFT', approved_hash = NULL, approved_at = NULL,
                        grounding_passed = ?, grounding_issues_json = ?,
                        version = version + 1, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        recipient_email.strip().lower(),
                        recipient_source_url.strip(),
                        subject.strip(),
                        body.strip(),
                        attachment_path,
                        attachment_sha256,
                        payload_hash,
                        1 if grounding_passed else 0,
                        issues_json,
                        now,
                        existing["id"],
                    ),
                )
                return int(existing["id"])

            cur = conn.execute(
                """
                INSERT INTO email_drafts (
                    job_id, recipient_email, recipient_source_url, subject, body,
                    attachment_path, attachment_sha256, payload_hash, status,
                    grounding_passed, grounding_issues_json, version, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'DRAFT', ?, ?, 1, ?, ?)
                """,
                (
                    job_id,
                    recipient_email.strip().lower(),
                    recipient_source_url.strip(),
                    subject.strip(),
                    body.strip(),
                    attachment_path,
                    attachment_sha256,
                    payload_hash,
                    1 if grounding_passed else 0,
                    issues_json,
                    now,
                    now,
                ),
            )
            draft_id = int(cur.lastrowid)
            conn.execute(
                """
                INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
                VALUES (?, ?, 'DRAFT_CREATED', ?, ?)
                """,
                (job_id, draft_id, f"Draft created for {recipient_email.strip().lower()}", now),
            )
            return draft_id

    def get_draft(self, draft_id: int) -> Optional[Dict[str, Any]]:
        with self.db.session() as conn:
            row = conn.execute(
                """
                SELECT d.*, j.title AS job_title, j.official_url, j.status AS job_status,
                       o.name AS organization_name
                FROM email_drafts d
                JOIN jobs j ON j.id = d.job_id
                JOIN organizations o ON o.id = j.org_id
                WHERE d.id = ?
                """,
                (draft_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_history(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute(
                """
                SELECT h.*, j.title AS job_title, j.official_url, o.name AS organization_name
                FROM application_history h
                JOIN jobs j ON j.id = h.job_id
                JOIN organizations o ON o.id = j.org_id
                ORDER BY h.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def list_send_attempts(self, limit: int = 200) -> List[Dict[str, Any]]:
        with self.db.session() as conn:
            rows = conn.execute(
                """
                SELECT s.*, j.title AS job_title, j.official_url, o.name AS organization_name
                FROM send_attempts s
                JOIN jobs j ON j.id = s.job_id
                JOIN organizations o ON o.id = j.org_id
                ORDER BY s.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(r) for r in rows]

    def log_history_event(
        self, job_id: int, event_type: str, details: str = "", draft_id: Optional[int] = None
    ) -> None:
        with self.db.immediate_transaction() as conn:
            conn.execute(
                """
                INSERT INTO application_history (job_id, draft_id, event_type, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (job_id, draft_id, event_type, details, _utc_now()),
            )

    def get_dashboard_metrics(self) -> Dict[str, int]:
        with self.db.session() as conn:
            active_jobs = conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'active'").fetchone()[0]
            email_jobs = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = 'active' AND apply_mode IN ('email', 'both')"
            ).fetchone()[0]
            drafts_pending = conn.execute(
                "SELECT COUNT(*) FROM email_drafts WHERE status = 'DRAFT'"
            ).fetchone()[0]
            drafts_approved = conn.execute(
                "SELECT COUNT(*) FROM email_drafts WHERE status = 'APPROVED'"
            ).fetchone()[0]
            sent_live = conn.execute(
                "SELECT COUNT(*) FROM send_attempts WHERE is_dry_run = 0 AND status = 'SENT'"
            ).fetchone()[0]
            sent_dry = conn.execute(
                "SELECT COUNT(*) FROM send_attempts WHERE is_dry_run = 1 AND status = 'DRY_RUN_SENT'"
            ).fetchone()[0]
        return {
            "active_jobs": int(active_jobs),
            "email_jobs": int(email_jobs),
            "drafts_pending": int(drafts_pending),
            "drafts_approved": int(drafts_approved),
            "sent_live": int(sent_live),
            "sent_dry": int(sent_dry),
        }
