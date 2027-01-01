"""Tests for the explainable 100-point matching rubric."""

from __future__ import annotations

from roboscout.matching import score_job_deterministic
from roboscout.schemas import (
    ApplyMode,
    CandidateProfile,
    DiscoveredJob,
    EligibilityStatus,
    JobStatus,
    OrgType,
    RoleType,
    VerificationResult,
)


def test_matching_rubric_high_and_low_scores_are_bounded_and_explainable() -> None:
    profile = CandidateProfile(
        full_name="Test Student",
        graduation_year=2028,
        skills=["Python", "C++", "ROS2", "MuJoCo", "Isaac Sim", "Reinforcement Learning", "Computer Vision"],
        robotics_domains=["Physical AI", "Perception", "Autonomous Systems"],
        target_countries=["IN", "DE", "CH", "NL", "SG"],
    )

    strong_job = DiscoveredJob(
        title="Physical AI & ROS2 Robotics Intern",
        organization_name="ZurichBot Lab",
        official_url="https://zurichbot.example.ch/intern",
        source_url="https://zurichbot.example.ch/",
        org_type=OrgType.RESEARCH_LAB,
        location_raw="Zurich, Switzerland",
        country_code="CH",
    )
    strong_ver = VerificationResult(
        official_url=strong_job.official_url,
        final_url=strong_job.official_url,
        status=JobStatus.ACTIVE,
        apply_mode=ApplyMode.EMAIL,
        role_type=RoleType.INTERNSHIP,
        country_code="CH",
        eligibility_2028=EligibilityStatus.ELIGIBLE,
        eligibility_notes="Open to 2028 graduates.",
        sanitized_description="Looking for a Python, C++, ROS2, MuJoCo, and Isaac Sim intern for reinforcement learning and computer vision.",
    )
    strong_score = score_job_deterministic(profile, strong_job, strong_ver)
    assert strong_score.total_score == (
        strong_score.skill_score
        + strong_score.role_score
        + strong_score.eligibility_score
        + strong_score.location_score
    )
    assert strong_score.total_score >= 80
    assert "ros2" in strong_score.matched_skills
    assert strong_score.reasons

    weak_job = DiscoveredJob(
        title="Senior Principal Robotics Director",
        organization_name="FarAway Corp",
        official_url="https://faraway.example.com/director",
        source_url="https://faraway.example.com/",
        location_raw="New York, USA",
    )
    weak_ver = VerificationResult(
        official_url=weak_job.official_url,
        final_url=weak_job.official_url,
        status=JobStatus.EXPIRED,
        role_type=RoleType.OTHER,
        eligibility_2028=EligibilityStatus.INELIGIBLE,
        eligibility_notes="Requires 10+ years experience.",
        sanitized_description="Executive leadership role.",
    )
    weak_score = score_job_deterministic(profile, weak_job, weak_ver)
    assert 0 <= weak_score.total_score <= 100
    assert weak_score.total_score < 25
    assert weak_score.risk_flags
