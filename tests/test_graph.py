"""End-to-end LangGraph workflow test & architectural air-gap assertion."""

from __future__ import annotations

import ast
from pathlib import Path

from roboscout.config import Settings
from roboscout.db import RoboScoutRepository, init_db
from roboscout.graph import build_discovery_graph, run_discovery_pipeline
from roboscout.schemas import (
    ApplyMode,
    CandidateProfile,
    DiscoveredJob,
    EligibilityStatus,
    JobStatus,
    OrgType,
    RoleType,
    VerificationResult,
    VerifiedEmailContact,
)


def test_ai_and_scheduler_modules_never_import_sending_or_gmail() -> None:
    src_root = Path(__file__).resolve().parents[1] / "src" / "roboscout"
    isolated_pkgs = ("discovery", "verification", "matching", "drafting", "graph", "scheduling")
    forbidden = ("roboscout.sending", "gmail_sender", "gmail_auth", "googleapiclient", "google_auth_oauthlib")

    for pkg in isolated_pkgs:
        for py_file in (src_root / pkg).rglob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        assert not any(f in alias.name for f in forbidden), f"Forbidden import {alias.name} in {py_file}"
                elif isinstance(node, ast.ImportFrom) and node.module:
                    assert not any(f in node.module for f in forbidden), f"Forbidden import {node.module} in {py_file}"


def test_langgraph_pipeline_runs_end_to_end_without_send_node(tmp_path: Path) -> None:
    db = init_db(tmp_path / "test.db")
    repo = RoboScoutRepository(db)
    repo.save_candidate_profile(
        CandidateProfile(
            full_name="Aarav Sharma",
            graduation_year=2028,
            skills=["Python", "ROS2", "MuJoCo", "Reinforcement Learning"],
            robotics_domains=["Physical AI", "Autonomous Systems"],
        )
    )
    settings = Settings(db_path=tmp_path / "test.db", dry_run=True, gemini_api_key="", tavily_api_key="")

    compiled = build_discovery_graph(settings, repo)
    assert "send" not in compiled.nodes
    assert set(compiled.nodes.keys()) >= {"load_profile", "discover", "verify", "match", "draft"}

    job_email = DiscoveredJob(
        title="ROS2 & MuJoCo Intern",
        organization_name="SwissBot",
        official_url="https://swissbot.example.ch/jobs/1",
        source_url="https://swissbot.example.ch/",
        org_type=OrgType.STARTUP,
        country_code="CH",
    )
    job_portal = DiscoveredJob(
        title="Autonomous Systems Intern",
        organization_name="SingBot",
        official_url="https://singbot.example.sg/jobs/2",
        source_url="https://singbot.example.sg/",
        org_type=OrgType.MNC,
        country_code="SG",
    )

    def fake_verify(job: DiscoveredJob, _profile: CandidateProfile):
        if "swissbot" in job.official_url:
            return (
                VerificationResult(
                    official_url=job.official_url,
                    final_url=job.official_url,
                    status=JobStatus.ACTIVE,
                    apply_mode=ApplyMode.EMAIL,
                    role_type=RoleType.INTERNSHIP,
                    country_code="CH",
                    eligibility_2028=EligibilityStatus.ELIGIBLE,
                    sanitized_description="ROS2 and MuJoCo RL internship.",
                    verified_emails=[
                        VerifiedEmailContact(
                            email="intern@swissbot.example.ch",
                            source_url=job.official_url,
                            evidence_snippet="intern@swissbot.example.ch",
                        )
                    ],
                ),
                [],
            )
        return (
            VerificationResult(
                official_url=job.official_url,
                final_url=job.official_url,
                status=JobStatus.ACTIVE,
                apply_mode=ApplyMode.PORTAL,
                role_type=RoleType.INTERNSHIP,
                country_code="SG",
                eligibility_2028=EligibilityStatus.ELIGIBLE,
                sanitized_description="Autonomous systems internship.",
            ),
            [],
        )

    summary = run_discovery_pipeline(
        settings,
        repo,
        trigger_source="manual",
        discover_override=lambda _s, _p: [job_email, job_portal],
        verify_override=fake_verify,
    )
    assert summary["jobs_discovered"] == 2
    assert summary["jobs_verified"] == 2
    assert summary["jobs_matched"] == 2
    assert summary["drafts_created"] == 1  # Portal-only job gets NO draft
    assert repo.get_dashboard_metrics()["sent_live"] == 0
