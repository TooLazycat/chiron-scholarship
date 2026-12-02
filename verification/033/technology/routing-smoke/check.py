"""Run with PYTHONPATH=src:. and a fresh public-only temporary database."""

import hashlib
import json
import platform
import subprocess
import tempfile
from dataclasses import replace
from pathlib import Path

from chiron.collection_admin import Capture
from chiron.collectors.runtime import run_collection
from chiron.core import Source
from chiron.opportunities import OpportunityStore
from chiron.skill_discovery import GitHubRepositorySearch
from chiron.skill_monitor import monitor_skills
from chiron.skill_registry import discover_skills, inspect_skill, review_skill
from tests.test_skill_v02 import Directory, repository

ROOT = Path(__file__).resolve().parents[4]
REGISTRY = ROOT / "configs/skill_registry.json"


def smoke():
    home = "https://public.example.org/feed"
    rss = "<rss><channel><title>모집 안내</title><item>"
    capture = Capture({home: {"media_type": "application/rss+xml", "body": rss}})
    src = Source("publicfeed", "합성 공개 피드", "external", home, "board-rule")
    scan, _ = run_collection(
        src, {"format": "rss"}, capture, mode="fixture", max_pages=1, retries=0
    )
    with tempfile.TemporaryDirectory() as tmp:
        store = OpportunityStore(Path(tmp))
        unknown = replace(scan, failure_code="UNMAPPED_FIXTURE_FAILURE", stages={})
        store.apply([scan, unknown])
        observed = monitor_skills(REGISTRY, store.db, mode="fixture")
        signals = observed["signals"]
        assert observed["scans_processed"] == 2 and [s["code"] for s in signals] == [
            "FEED_PARSE_FAILED"
        ]
        plan = {c["name"]: c for c in signals[0]["candidates"]}
        assert plan["defusedxml"]["action"] == "COMPARE_PINNED_PROBE"
        assert plan["feedparser"]["action"] == "REVIEW_CANDIDATE"
        assert observed["evaluations_started"] == 1
        prior = inspect_skill(REGISTRY, "defusedxml", db=store.db)
        review_skill(
            REGISTRY,
            "defusedxml",
            db=store.db,
            expected="REVIEWED",
            target="REJECTED",
            reason="synthetic operator rejection",
            evidence="tests/test_skill_v02.py",
            expected_revision=prior["revision_key"],
        )
        directory = Directory(
            {
                "incomplete_results": False,
                "items": [repository("tiran/defusedxml"), repository("Example/MetadataOnly")],
            }
        )
        provider = GitHubRepositorySearch(directory)
        try:
            discover_skills(
                REGISTRY, "UNMAPPED_FIXTURE_FAILURE", github=True, provider=provider, db=store.db
            )
        except ValueError:
            pass
        else:
            raise AssertionError("Unmapped diagnostic accepted")
        assert not directory.urls
        found = discover_skills(
            REGISTRY, "FEED_PARSE_FAILED", github=True, provider=provider, db=store.db
        )
        assert len(directory.urls) == 1
        names = [r["name"] for r in found["candidates"]]
        assert names == ["feedparser", "Example/MetadataOnly"] and found["installed_count"] == 0
        assert inspect_skill(REGISTRY, "defusedxml", db=store.db)["state"] == "REJECTED"
    return {
        "commit": subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip(),
        "python": platform.python_version(),
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "registry_sha256": hashlib.sha256(REGISTRY.read_bytes()).hexdigest(),
        "rss_sha256": hashlib.sha256(rss.encode()).hexdigest(),
        "scans": 2,
        "codes": [s["code"] for s in signals],
        "plan": plan,
        "pinned_comparison": [
            {k: r[k] for k in ("name", "state", "status", "next_action") if k in r}
            for r in observed["runs"]
        ],
        "unknown_diagnostic_provider_requests": 0,
        "network": "No network; synthetic public API metadata replay",
        "replay_requests": len(directory.urls),
        "rejected_origin": "https://github.com/tiran/defusedxml",
        "remaining": names,
        "installed": found["installed_count"],
    }


if __name__ == "__main__":
    print(json.dumps(smoke(), indent=2, ensure_ascii=False))
