"""Tests for public ATS connectors (Greenhouse, Lever, Ashby), Tavily, and dedupe."""

from __future__ import annotations

import httpx

from roboscout.discovery import (
    build_discovery_queries,
    deduplicate_jobs,
    discover_via_tavily,
    fetch_ashby_jobs,
    fetch_greenhouse_jobs,
    fetch_lever_jobs,
)
from roboscout.schemas import DiscoveredJob, OrgType


def test_build_discovery_queries_covers_regions_and_ats() -> None:
    queries = build_discovery_queries(["DE", "CH", "SG"], graduation_year=2028)
    joined = " ".join(queries)
    assert "greenhouse.io" in joined
    assert "lever.co" in joined
    assert "ashbyhq.com" in joined
    assert "Germany" in joined
    assert "Switzerland" in joined
    assert "Singapore" in joined


def test_greenhouse_connector_filters_target_countries_and_robotics() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": 1,
                        "title": "Robotics Software Intern",
                        "location": {"name": "Munich, Germany"},
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                        "content": "<p>Work with ROS2 and MuJoCo in Munich.</p>",
                        "updated_at": "2027-01-01T00:00:00Z",
                    },
                    {
                        "id": 2,
                        "title": "Account Executive",
                        "location": {"name": "Munich, Germany"},
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
                        "content": "<p>Enterprise SaaS sales role.</p>",
                    },
                    {
                        "id": 3,
                        "title": "Robotics Intern",
                        "location": {"name": "Austin, USA"},
                        "absolute_url": "https://boards.greenhouse.io/acme/jobs/3",
                        "content": "<p>ROS2 perception internship in Austin.</p>",
                    },
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        jobs = fetch_greenhouse_jobs(
            "acme",
            org_type=OrgType.STARTUP,
            target_countries=["DE", "CH"],
            client=client,
        )
    assert len(jobs) == 1
    assert jobs[0].title == "Robotics Software Intern"
    assert jobs[0].country_code == "DE"


def test_lever_and_ashby_connectors_and_404_safety() -> None:
    def lever_handler(request: httpx.Request) -> httpx.Response:
        if "missing" in str(request.url):
            return httpx.Response(404)
        return httpx.Response(
            200,
            json=[
                {
                    "id": "lv1",
                    "text": "Reinforcement Learning Intern",
                    "hostedUrl": "https://jobs.lever.co/botlab/lv1",
                    "categories": {"location": "Zurich, Switzerland", "commitment": "Intern"},
                    "descriptionPlain": "Train locomotion policies in Isaac Sim and MuJoCo.",
                    "createdAt": 1700000000000,
                }
            ],
        )

    def ashby_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jobs": [
                    {
                        "id": "ab1",
                        "title": "Computer Vision Intern",
                        "location": "Singapore",
                        "jobUrl": "https://jobs.ashbyhq.com/sgbot/ab1",
                        "descriptionHtml": "<p>3D perception & SLAM using ROS2.</p>",
                        "isListed": True,
                    },
                    {
                        "id": "ab2",
                        "title": "Unlisted Role",
                        "location": "Singapore",
                        "jobUrl": "https://jobs.ashbyhq.com/sgbot/ab2",
                        "descriptionHtml": "<p>ROS2</p>",
                        "isListed": False,
                    },
                ]
            },
        )

    with httpx.Client(transport=httpx.MockTransport(lever_handler)) as c_lever:
        assert fetch_lever_jobs("missing", client=c_lever) == []
        lv_jobs = fetch_lever_jobs("botlab", target_countries=["CH"], client=c_lever)
        assert len(lv_jobs) == 1 and lv_jobs[0].country_code == "CH"

    with httpx.Client(transport=httpx.MockTransport(ashby_handler)) as c_ashby:
        ab_jobs = fetch_ashby_jobs("sgbot", target_countries=["SG"], client=c_ashby)
        assert len(ab_jobs) == 1 and ab_jobs[0].country_code == "SG"


def test_tavily_discovery_blocks_unsafe_urls_and_deduplicates() -> None:
    class FakeTavily:
        def __init__(self, api_key: str) -> None:
            self.api_key = api_key

        def search(self, query: str, max_results: int, search_depth: str) -> dict:
            return {
                "results": [
                    {
                        "title": "Perception Intern - DelftBot",
                        "url": "https://careers.delftbot.nl/jobs/1?utm_source=tavily",
                        "content": "Perception and ROS2 internship in Delft, Netherlands.",
                    },
                    {
                        "title": "Local Admin",
                        "url": "http://127.0.0.1:8080/secret",
                        "content": "Internal endpoint",
                    },
                ]
            }

    jobs = discover_via_tavily(
        ["robotics intern NL"],
        api_key="tvly-test",
        client_factory=FakeTavily,
        validate_dns=False,
    )
    assert len(jobs) == 1
    assert jobs[0].country_code == "NL"

    dup = DiscoveredJob(
        title="Perception Intern - DelftBot",
        organization_name="DelftBot",
        official_url="https://careers.delftbot.nl/jobs/1/?ref=board",
        source_url="https://careers.delftbot.nl/",
        country_code="NL",
    )
    assert len(deduplicate_jobs([jobs[0], dup])) == 1
