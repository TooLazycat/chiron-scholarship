import asyncio
import hashlib
import json
import os
import tempfile
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx
from contest_engines import ENGINE_HANDLERS
from contest_output import safe_result
from managed import ManagedIngress
from official_seed import OFFICIAL_FACTS, SOURCE_ID
from seed import seed

from chiron import __version__
from chiron.integrations.public_api import PUBLIC_TOOLS
from chiron.integrations.remote_mcp import create_app
from chiron.scholarship_demo import SOURCE


async def verify():
    with tempfile.TemporaryDirectory(prefix="chiron-contest-test-") as tmp:
        data = Path(tmp) / "public-data"
        seed(data)
        db = data / "public.sqlite3"
        before = hashlib.sha256(db.read_bytes()).hexdigest()
        db.chmod(0o444)
        data.chmod(0o555)
        os.environ["CHIRON_FREEZE"] = "1"
        app = create_app(data)
        try:
            async with app.router.lifespan_context(app):
                transport = httpx.ASGITransport(
                    app=ManagedIngress(app, data), client=("192.0.2.2", 45000)
                )
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="https://chiron-demo.example",
                    headers={"Accept": "application/json, text/event-stream"},
                ) as client:
                    assert (await client.get("/")).status_code == 200
                    assert (await client.get("/healthz")).status_code == 200
                    assert (await client.get("/readyz")).json() == {"status": "ready"}
                    assert (
                        await client.post(
                            "/mcp",
                            headers={"Origin": "https://an-untrusted.example"},
                            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                        )
                    ).status_code == 403
                    assert (await client.post("/mcp/personal", json={})).status_code == 404

                    async def call(method, params=None):
                        body = {"jsonrpc": "2.0", "id": 1, "method": method}
                        if params is not None:
                            body["params"] = params
                        response = await client.post(
                            "/" if method == "initialize" else "/mcp", json=body
                        )
                        assert response.status_code == 200, response.text
                        return response.json()["result"]

                    handshake = await call(
                        "initialize",
                        {
                            "protocolVersion": "2025-11-25",
                            "capabilities": {},
                            "clientInfo": {"name": "chiron-builder-check", "version": "1.0"},
                        },
                    )
                    client.headers["MCP-Protocol-Version"] = handshake["protocolVersion"]
                    assert (
                        await client.post(
                            "/mcp",
                            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                        )
                    ).status_code == 202

                    advertised = {item["name"] for item in (await call("tools/list"))["tools"]}
                    assert advertised == PUBLIC_TOOLS | ENGINE_HANDLERS.keys()
                    invoked = {}

                    async def tool(name, **arguments):
                        started = perf_counter()
                        response = await call("tools/call", {"name": name, "arguments": arguments})
                        invoked.setdefault(name, []).append((perf_counter() - started) * 1000)
                        assert not response.get("isError"), response
                        assert (
                            json.loads(response["content"][0]["text"])
                            == response["structuredContent"]
                        )
                        return response["structuredContent"]

                    await tool("get_coverage")
                    await tool("list_sources")
                    await tool("get_source_status", source_id=SOURCE.id)
                    found = await tool("search_opportunities", keyword="장학", source_id=SOURCE.id)
                    assert found["items"], found
                    key = found["items"][0]["id"]
                    for name in (
                        "get_opportunity",
                        "get_opportunity_evidence",
                        "get_opportunity_history",
                    ):
                        result = await tool(name, opportunity_id=key)
                        assert result["id"] == key, result
                    assert (await call("tools/call", {"name": "get_profile", "arguments": {}}))[
                        "isError"
                    ]
                    unsafe = await call(
                        "tools/call",
                        {
                            "name": "get_opportunity_evidence",
                            "arguments": {"opportunity_id": key, "action": "extraction_task"},
                        },
                    )
                    assert unsafe["isError"] and unsafe["structuredContent"] == {
                        "code": "PUBLIC_RESULT_UNAVAILABLE"
                    }
                    official = await tool(
                        "search_opportunities", keyword="국가", source_id=SOURCE_ID
                    )
                    assert len(official["items"]) == 2, official
                    for item in official["items"]:
                        detail = await tool("get_opportunity", opportunity_id=item["id"])
                        evidence = await tool("get_opportunity_evidence", opportunity_id=item["id"])
                        assert detail["official_url"] in OFFICIAL_FACTS
                        assert detail["data_origin"] == "publisher_snapshot"
                        assert detail["evidence"]["deadline_at"]["status"] == "VERIFIED"
                        assert detail["documents_deadline_at"] == "2027-01-14T18:00:00+09:00"
                        assert evidence["evidence"]["deadline_at"]["url"] == detail["official_url"]
                        assert evidence["evidence"]["documents_deadline_at"]["value"] is not None
                        assert evidence["evidence"]["eligibility"]["status"] == "PARTIAL"
                    assert (await tool("search_opportunities", keyword="지구해양B712문화장학금"))[
                        "items"
                    ] == []
                    base = await tool("search_opportunities", keyword="", source_id=SOURCE.id)
                    fixtures = {
                        item["official_url"].rsplit("/", 1)[-1]: item["id"]
                        for item in base["items"]
                    }
                    assert len(fixtures) == 5
                    living, work, missing = (
                        fixtures[name] for name in ("living", "work", "missing")
                    )
                    for profile, decision in (
                        ("third_year", "ELIGIBLE"),
                        ("missing_academics", "NEEDS_VERIFICATION"),
                    ):
                        item = await tool(
                            "evaluate_eligibility", opportunity_id=living, profile_id=profile
                        )
                        assert item["decision"] == decision and item["scope"] == "synthetic_demo", (
                            item
                        )
                    for profile, decision in (
                        ("first_year", "ELIGIBLE"),
                        ("third_year", "INELIGIBLE"),
                    ):
                        item = await tool(
                            "evaluate_eligibility",
                            opportunity_id=fixtures["excluded"],
                            profile_id=profile,
                        )
                        assert item["decision"] == decision, item
                    actual = await tool(
                        "evaluate_eligibility",
                        opportunity_id=official["items"][0]["id"],
                        profile_id="third_year",
                    )
                    assert (
                        actual["decision"] == "NEEDS_VERIFICATION"
                        and actual["scope"] == "official_snapshot_only"
                    )
                    ranks = [
                        await tool("recommend_opportunities", profile_id="third_year")
                        for _ in range(4)
                    ]
                    assert ranks[0]["eligible"][0] == living and all(
                        rank == ranks[0] for rank in ranks[1:]
                    )
                    rank = await tool("recommend_opportunities", profile_id="first_year")
                    assert rank["eligible"][0] == fixtures["excluded"]
                    funding = await tool(
                        "compare_funding",
                        opportunity_ids=[living, work, missing],
                        profile_id="third_year",
                    )
                    assert (
                        len(funding["combinations"]) == 4
                        and funding["guaranteed_payout_krw"] is None
                    )
                    prep = await tool(
                        "prepare_application", opportunity_id=living, availability_id="enough_time"
                    )
                    assert (
                        prep["draft_validation"]["facts_verified"] is True
                        and len(prep["schedule"]) == 3
                    ), prep
                    short = await tool(
                        "prepare_application", opportunity_id=living, availability_id="short_window"
                    )
                    assert not short["schedule"] and short["unscheduled_tasks"]
                    rejected = await call(
                        "tools/call",
                        {"name": "recommend_opportunities", "arguments": {"profile_id": "unknown"}},
                    )
                    assert rejected["isError"] and rejected["structuredContent"] == {
                        "code": "PUBLIC_RESULT_UNAVAILABLE"
                    }
                    assert set(invoked) == advertised
                    known_url = next(iter(OFFICIAL_FACTS))
                    untrusted = {
                        "id": "a" * 32,
                        "official_url": known_url,
                        "title": "UNVERIFIED_SOURCE_TEXT",
                        "evidence": {
                            "eligibility": {
                                "value": "UNVERIFIED_SOURCE_TEXT",
                                "quote": "UNVERIFIED_SOURCE_TEXT",
                            },
                            "deadline_at": {"value": "UNVERIFIED_SOURCE_TEXT"},
                        },
                    }
                    assert "UNVERIFIED_SOURCE_TEXT" not in json.dumps(
                        safe_result("get_opportunity", untrusted)
                    )
                    untrusted["official_url"] = "https://example.net/not-approved"
                    assert safe_result("get_opportunity", untrusted) is None
            assert hashlib.sha256(db.read_bytes()).hexdigest() == before
            assert {path.name for path in data.iterdir()} == {"public.sqlite3"}
            return {
                "version": __version__,
                "transport": "Streamable HTTP over ASGI",
                "network_and_vendor_ingress": "NOT_TESTED",
                "protocol": handshake["protocolVersion"],
                "public_operations": sorted(PUBLIC_TOOLS),
                "extra_operations": sorted(ENGINE_HANDLERS),
                "successful_tool_calls": sum(map(len, invoked.values())),
                "stable_ranking_repeats": 4,
                "mcp_latency_ms": {
                    name: {
                        "count": len(times),
                        "median": round(median(times), 2),
                        "max": round(max(times), 2),
                    }
                    for name, times in sorted(invoked.items())
                },
                "public_db_unchanged": True,
                "private_db_present": False,
                "personal_path_status": 404,
                "untrusted_origin_status": 403,
                "synthetic_notices": 5,
                "official_snapshot_notices": 2,
                "content_identical_to_structured": True,
                "non_evidence_action_refused": True,
                "sample_id": key,
            }
        finally:
            data.chmod(0o755)
            db.chmod(0o644)


print(json.dumps(asyncio.run(verify()), ensure_ascii=False, indent=2))
