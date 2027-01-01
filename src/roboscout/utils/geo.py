"""Geography and domain helpers for RoboScout AI."""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

COUNTRY_NAMES = {
    "IN": "India",
    "DE": "Germany",
    "CH": "Switzerland",
    "NL": "Netherlands",
    "SG": "Singapore",
}

_COUNTRY_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("IN", re.compile(r"\b(?:india|bengaluru|bangalore|hyderabad|pune|chennai|mumbai|delhi|noida|gurgaon|gurugram|iit|iisc)\b", re.I)),
    ("DE", re.compile(r"\b(?:germany|deutschland|munich|münchen|berlin|stuttgart|karlsruhe|aachen|dresden|frankfurt|hamburg|darmstadt|tübingen|tuebingen|dfki|dlr|tum)\b", re.I)),
    ("CH", re.compile(r"\b(?:switzerland|schweiz|suisse|zurich|zürich|lausanne|geneva|genève|basel|bern|lugano|winterthur|eth\s*z[uü]rich|epfl)\b", re.I)),
    ("NL", re.compile(r"\b(?:netherlands|holland|amsterdam|delft|eindhoven|utrecht|rotterdam|twente|enschede|leiden|tu\s*delft|tu/e)\b", re.I)),
    ("SG", re.compile(r"\b(?:singapore|one-north|kent\s*ridge|jurong|nus|ntu\s*singapore|a\*star)\b", re.I)),
)

CORE_ROBOTICS_KEYWORDS: Tuple[Tuple[str, str], ...] = (
    ("physical ai", "Physical AI"),
    ("embodied ai", "Physical AI"),
    ("robotics software", "Robotics Software"),
    ("robotics engineer", "Robotics Software"),
    ("robotic", "Robotics Software"),
    ("computer vision", "Computer Vision"),
    ("3d vision", "Computer Vision"),
    ("slam", "Perception"),
    ("perception", "Perception"),
    ("sensor fusion", "Perception"),
    ("lidar", "Perception"),
    ("autonomous system", "Autonomous Systems"),
    ("autonomy", "Autonomous Systems"),
    ("autonomous", "Autonomous Systems"),
    ("motion planning", "Autonomous Systems"),
    ("reinforcement learning", "Reinforcement Learning"),
    ("sim-to-real", "Reinforcement Learning"),
    ("sim2real", "Reinforcement Learning"),
    ("isaac sim", "Isaac Sim"),
    ("isaac gym", "Isaac Sim"),
    ("isaac lab", "Isaac Sim"),
    ("mujoco", "MuJoCo"),
    ("ros2", "ROS2"),
    ("ros 2", "ROS2"),
    ("ros", "ROS2"),
)

ADDITIONAL_TECH_SKILLS: Tuple[str, ...] = (
    "python",
    "c++",
    "pytorch",
    "tensorflow",
    "jax",
    "opencv",
    "cuda",
    "docker",
    "linux",
    "git",
    "gazebo",
    "moveit",
    "nav2",
    "px4",
    "ardupilot",
    "eigen",
    "pcl",
    "onnx",
    "tensorrt",
    "kalman filter",
    "control theory",
    "mpc",
    "inverse kinematics",
    "vla",
    "diffusion policy",
    "imitation learning",
)


def detect_country_code(text: str) -> Optional[str]:
    """Infer target ISO country code (IN/DE/CH/NL/SG) from location or description text."""
    if not text:
        return None
    for code, pattern in _COUNTRY_PATTERNS:
        if pattern.search(text):
            return code
    return None


def detect_domains(text: str) -> List[str]:
    """Extract canonical robotics domain tags found in text."""
    if not text:
        return []
    lower = text.lower()
    found: List[str] = []
    seen = set()
    for needle, canonical in CORE_ROBOTICS_KEYWORDS:
        if re.search(rf"\b{re.escape(needle)}\b", lower) and canonical not in seen:
            found.append(canonical)
            seen.add(canonical)
    return found


def detect_work_mode(text: str) -> str:
    if not text:
        return "unknown"
    lower = text.lower()
    if re.search(r"\b(?:remote|work\s+from\s+home)\b", lower):
        if "hybrid" in lower:
            return "hybrid"
        return "remote"
    if "hybrid" in lower:
        return "hybrid"
    if re.search(r"\b(?:on[\s-]?site|in[\s-]?person|in\s+office)\b", lower):
        return "onsite"
    return "unknown"
