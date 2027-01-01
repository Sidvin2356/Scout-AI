"""Discovery query matrix generator for target robotics domains, roles, and regions."""

from __future__ import annotations

from typing import List, Optional

from roboscout.utils.geo import COUNTRY_NAMES

DEFAULT_DOMAINS = [
    "Physical AI",
    "Robotics Software",
    "Computer Vision Perception",
    "Autonomous Systems",
    "Reinforcement Learning robotics",
    "Isaac Sim MuJoCo ROS2",
]


def build_discovery_queries(
    target_countries: Optional[List[str]] = None,
    *,
    graduation_year: int = 2028,
    max_queries: int = 16,
) -> List[str]:
    """Generate focused Tavily search queries covering ATS boards, startups, MNCs, and labs."""
    codes = target_countries or ["IN", "DE", "CH", "NL", "SG"]
    countries = [COUNTRY_NAMES.get(c.upper(), c) for c in codes]

    queries: List[str] = []

    # 1. Public ATS boards (Greenhouse, Lever, Ashby)
    for country in countries:
        queries.append(
            f'(site:boards.greenhouse.io OR site:jobs.lever.co OR site:jobs.ashbyhq.com) '
            f'(robotics OR "physical AI" OR ROS2 OR MuJoCo OR "Isaac Sim" OR perception) '
            f'(intern OR internship OR student OR graduate) "{country}"'
        )

    # 2. Robotics research laboratories & universities
    for country in countries:
        queries.append(
            f'robotics research lab internship OR "working student" OR "research assistant" '
            f'("computer vision" OR "autonomous systems" OR "reinforcement learning" OR ROS2) "{country}"'
        )

    # 3. Startups & MNCs hiring 2028-eligible interns / new grads
    for domain in DEFAULT_DOMAINS[:4]:
        region_hint = " OR ".join(f'"{c}"' for c in countries)
        queries.append(
            f'{domain} internship OR "graduate" {graduation_year} robotics startup OR careers ({region_hint})'
        )

    return queries[:max_queries]
