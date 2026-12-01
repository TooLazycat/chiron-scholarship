"""Replay the zero-relevance defect through the selected checkout and its real stdio MCP."""

import argparse
import asyncio
import json
import sys
import tempfile
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch


async def wire(root, directory, token_path, arguments):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(
        command=sys.executable,
        args=[str(root / "run_chiron.py"), "--data-dir", str(directory), "mcp", "--personal"],
        env={"CHIRON_TOKEN_FILE": str(token_path)},
    )
    async with stdio_client(server) as channels, ClientSession(*channels) as client:
        await client.initialize()
        answer = await client.call_tool("recommend_opportunities", arguments)
        if answer.isError:
            raise RuntimeError("recommend_opportunities failed")
        return [x["opportunity"]["id"] for x in answer.structuredContent["items"]]


def run(root):
    sys.path.insert(0, str(root / "src"))
    from chiron import matching, service
    from chiron.core import Evidence, EvidenceStatus, Health, Record, Scan
    from chiron.scholarship_demo import FINANCIAL, PROFILE, SOURCE, seed_scholarship_demo

    clock = datetime.now(UTC)
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        app = service.Chiron(directory)
        keys = seed_scholarship_demo(app, clock=clock)
        # Deliberately misleading category and title. Only the field hints at a financial program.
        url = SOURCE.listing_url + "/partial-financial"
        field = Evidence("생활비 보조", url, "안내", "fixture", EvidenceStatus.PARTIAL)
        record = Record(
            "partial-financial", url, "푸른 디딤돌", ("general",), evidence={"funding_type": field}
        )
        app.public.apply(
            [
                Scan(
                    SOURCE,
                    Health.WORKING,
                    clock.isoformat(),
                    (record,),
                    window="synthetic classification",
                    page_limit=1,
                    pages_scanned=1,
                    items_seen=1,
                    listing_parsed=True,
                    mode="fixture",
                )
            ]
        )
        keys["partial"] = record.key
        token = app.memory.create_account()["token"]
        app.memory.put_financial_context(
            token, FINANCIAL, confirmed=True, expected_version=0, profile_patch=PROFILE
        )
        token_path = directory / "client.token"
        app.memory.grant_client(token, "codex", "read_only", token_path)
        pool = app.public.recommendation_pool
        recommender = service.recommend
        evaluate = matching.eligibility
        stages = {
            name: []
            for name in ("pool_ids", "scope_ids", "eligibility_evaluated", "relevance_evaluated")
        }
        match = matching.preference_matcher(PROFILE, [])
        by_title = {app.public.get(key)["title"]: key for key in keys.values()}

        def tracing_match(title, categories, details=()):
            stages["relevance_evaluated"].append(by_title[title])
            return match(title, categories, details)

        @contextmanager
        def traced_pool(*args, **kwargs):
            with pool(*args, **kwargs) as (items, total):

                def traced():
                    for item in items:
                        stages["pool_ids"].append(item["id"])
                        yield item

                yield traced(), total

        def rank(items, *args, **kwargs):
            def scope():
                for item in items:
                    stages["scope_ids"].append(item["id"])
                    yield item

            return recommender(scope(), *args, **(kwargs | {"matches": tracing_match}))

        def assess(item, profile):
            stages["eligibility_evaluated"].append(item["id"])
            return evaluate(item, profile)

        with (
            patch.object(app.public, "recommendation_pool", traced_pool),
            patch.object(service, "recommend", rank),
            patch.object(matching, "eligibility", assess),
        ):
            result = app.recommendations(token, category="financial_support", clock=clock)
        stages["ranked_service_ids"] = [x["opportunity"]["id"] for x in result["items"]]
        stages["mcp_returned_ids"] = asyncio.run(
            wire(root, directory, token_path, {"category": "financial_support"})
        )
        support = app.scholarships(token, clock=clock)
        target = app.public.get(keys["living"])
        profile = app.memory.read(token)["profile"]
        bypass = matching.recommend([target], profile, [], clock=clock)
        details = [
            v["value"]
            for field in matching.MATCH_FIELDS
            if (v := target["evidence"].get(field)) and v.get("value")
        ]
        target_score = matching.relevance_score(
            match(target["title"], target["categories"], details)
        )
        return {
            "dataset": "first-party synthetic cases; IDs stable; application dates relative to execution day",
            "observed_at": clock.isoformat(),
            "ids": keys,
            "stored": result["stored_opportunities"],
            "scope": {"category": "financial_support"},
            "target": {
                "id": target["id"],
                "eligibility": matching.eligibility(target, profile)["decision"],
                "relevance_score": target_score,
                "matched_after_bypassing_pool": bool(bypass),
            },
            "stages": stages,
            "counts": {name: len(values) for name, values in stages.items()},
            "scholarship_groups": {
                name: [x["id"] for x in support[name]]
                for name in ("eligible", "needs_verification", "excluded", "loans")
            },
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-root", type=Path, required=True)
    options = parser.parse_args()
    print(json.dumps(run(options.engine_root.resolve()), ensure_ascii=False, indent=2))
