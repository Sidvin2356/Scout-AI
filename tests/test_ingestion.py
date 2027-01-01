"""Tests for resume text ingestion and CandidateProfile building."""

from __future__ import annotations

from roboscout.ingestion.profile_builder import build_candidate_profile_from_text


def test_deterministic_profile_builder_preserves_factual_fields() -> None:
    resume = """
    Aarav Sharma
    aarav.sharma@uni-example.edu | https://github.com/aarav-robotics
    B.Tech in Mechanical Engineering, graduating 2028
    Skills: Python, C++, PyTorch, ROS2, MuJoCo, Isaac Sim, Computer Vision, Reinforcement Learning
    Experience: Robotics perception intern working on SLAM and sensor fusion.
    """
    profile = build_candidate_profile_from_text(
        resume,
        resume_sha256="abc123",
        gemini_api_key="",
        graduation_year=2028,
        target_countries=["IN", "DE", "CH", "NL", "SG"],
    )
    assert profile.full_name == "Aarav Sharma"
    assert profile.email == "aarav.sharma@uni-example.edu"
    assert profile.graduation_year == 2028
    assert profile.resume_sha256 == "abc123"
    assert "ros2" in [s.lower() for s in profile.skills] or "ROS2" in profile.robotics_domains
    assert "mujoco" in profile.tools_and_simulators
    assert "isaac sim" in profile.tools_and_simulators
