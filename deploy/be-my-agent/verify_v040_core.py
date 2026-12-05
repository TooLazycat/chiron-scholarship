"""Check the public Builder MCP contract using a published CHIRON wheel."""

import argparse
import asyncio
import hashlib
import importlib
import json
import os
import sysconfig
import tempfile
from collections import defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter

import httpx
from contest_engines import ENGINE_HANDLERS
from official_seed import OFFICIAL_FACTS, SOURCE_ID

import chiron
from chiron.integrations.public_api import PUBLIC_TOOLS
from chiron.integrations.remote_mcp import create_app
from chiron.scholarship_demo import SOURCE

WHEEL_SHA256 = "6b6d82d637f80444c701875617593ef0f23b4516f97a48e70681794462bebb05"
LEGACY_TOOLS = PUBLIC_TOOLS | ENGINE_HANDLERS.keys()
# Canonical input schemas and side-effect annotations observed on build.6 with
# published v0.3.3 and cross-checked with the published v0.4.0 wheel.
LEGACY_CONTRACT_SHA256 = "99ce3e675afddbbf2f983775f23352ad4ea0aca1c0ecf522ab1cc40b74f79cb0"
COPILOT_TOOLS = {"prepare_application_demo", "review_demo_writing"}
UNAVAILABLE = {"code": "PUBLIC_RESULT_UNAVAILABLE"}
CANARY = "UNREVIEWED_NOTICE_TEST_MARKER"


class McpProbe:
    def __init__(self, http):
        self.http = http
        self.latencies = defaultdict(list)
        self.failures_verified = 0

    async def call(self, method, params=None):
        request = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            request["params"] = params
        response = await self.http.post("/mcp", json=request)
        assert response.status_code == 200, response.text
        envelope = response.json()
        assert envelope["id"] == request["id"], envelope
        return envelope["result"]

    async def start(self):
        handshake = await self.call(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "chiron-builder-v040-core", "version": "1.0"},
            },
        )
        protocol = handshake["protocolVersion"]
        self.http.headers["MCP-Protocol-Version"] = protocol
        initialized = await self.http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        assert initialized.status_code == 202, initialized.text
        return protocol

    async def tool(self, name, *, reject=False, **kwargs):
        start = perf_counter()
        result = await self.call("tools/call", {"name": name, "arguments": kwargs})
        assert result.get("isError") is reject, (name, result)
        structured = result["structuredContent"]
        assert len(result["content"]) == 1 and result["content"][0]["type"] == "text", name
        content = result["content"][0]["text"]
        assert json.loads(content) == structured and CANARY not in content, name
        if reject:
            assert structured == UNAVAILABLE, (name, structured)
            self.failures_verified += 1
        else:
            self.latencies[name].append((perf_counter() - start) * 1000)
        return structured


async def ingress_checks(http):
    for path in ("/", "/healthz", "/readyz"):
        response = await http.get(path)
        assert response.status_code == 200, (path, response.text)
    denied_origin = await http.post(
        "/mcp",
        headers={"Origin": "https://not-approved.example"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert denied_origin.status_code == 403, denied_origin.text
    private = await http.post("/mcp/personal", json={})
    assert private.status_code == 404, private.text


async def discovery(mcp, extra_tools):
    tools = (await mcp.call("tools/list"))["tools"]
    names = {item["name"] for item in tools}
    assert len(tools) == len(names) and names == LEGACY_TOOLS | extra_tools, names
    for tool in tools:
        assert tool["inputSchema"]["type"] == "object", tool["name"]
        assert tool["annotations"].get("destructiveHint") is False, tool["name"]
        assert tool["annotations"].get("openWorldHint") is False, tool["name"]
    contract = {
        tool["name"]: {key: tool[key] for key in ("inputSchema", "annotations")}
        for tool in tools
        if tool["name"] in LEGACY_TOOLS
    }
    canonical = json.dumps(contract, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    assert hashlib.sha256(canonical.encode()).hexdigest() == LEGACY_CONTRACT_SHA256
    evidence = next(item for item in tools if item["name"] == "get_opportunity_evidence")
    assert evidence["inputSchema"]["additionalProperties"] is False
    assert set(evidence["inputSchema"]["properties"]) == {"opportunity_id"}
    return names


async def verify_catalog(mcp, notice_path):
    coverage = await mcp.tool("get_coverage")
    assert coverage["mode"] == "saved_snapshot" and not coverage["checked_live_for_this_request"]
    sources = {item["id"] for item in (await mcp.tool("list_sources"))["sources"]}
    found = await mcp.tool("search_opportunities", keyword="", source_id=SOURCE.id)
    fixtures = {
        row["official_url"].rsplit("/", 1)[-1]: row["id"]
        for row in found["items"]
        if row["data_origin"] == "synthetic_example" and row["title"].startswith("[합성]")
    }
    assert fixtures.keys() == {"living", "work", "missing", "excluded", "loan"}, fixtures
    sample = fixtures["living"]
    for name in ("get_opportunity", "get_opportunity_evidence"):
        result = await mcp.tool(name, opportunity_id=sample)
        assert result["id"] == sample and result["data_origin"] == "synthetic_example"
    history = await mcp.tool("get_opportunity_history", opportunity_id=sample)
    assert history["id"] == sample and history["versions"][0]["source_id"] == SOURCE.id
    assert not (await mcp.tool("search_opportunities", keyword="존재불가B712모의사업"))["items"]

    official = {SOURCE_ID: OFFICIAL_FACTS}
    if notice_path is not None:
        notices = json.loads(notice_path.read_bytes())
        official.update(
            (source["id"], {item["official_url"]: item for item in source["records"]})
            for source in notices["sources"]
        )
    assert sources == {SOURCE.id, *official}, sources
    assert coverage["stored_unique_opportunities"] == len(fixtures) + sum(
        map(len, official.values())
    )
    for source_id in (SOURCE.id, *official):
        status = await mcp.tool("get_source_status", source_id=source_id)
        assert status["source"]["id"] == source_id
    official_ids = set()
    for source_id, records in official.items():
        items = (await mcp.tool("search_opportunities", source_id=source_id))["items"]
        assert {item["official_url"] for item in items} == records.keys(), (source_id, items)
        for item in items:
            key = item["id"]
            official_ids.add(key)
            detail = await mcp.tool("get_opportunity", opportunity_id=key)
            evidence = await mcp.tool("get_opportunity_evidence", opportunity_id=key)
            known = records[item["official_url"]]
            assert detail["title"] == known["title"], detail
            assert detail["category"] == known["category"], detail
            assert detail["observed_at"] and detail["checked_live_for_this_request"] is False
            assert detail["data_origin"] == evidence["data_origin"] == "publisher_snapshot"
            assert evidence["official_url"] == detail["official_url"] == item["official_url"]
            if known.get("deadline_at"):
                deadline = evidence["evidence"]["deadline_at"]
                assert (
                    deadline["status"] == "VERIFIED" and deadline["value"] == known["deadline_at"]
                )
            eligibility = evidence["evidence"].get("eligibility", {"status": "UNVERIFIED"})
            assert eligibility["status"] in {"PARTIAL", "UNVERIFIED"}
            if "verification" in known:
                snapshot = detail["snapshot"]
                assert snapshot == evidence["snapshot"]
                assert all(
                    snapshot[field] == known[field]
                    for field in ("starts_at", "deadline_at", "scope", "verification")
                )
                assert eligibility["status"] == known["verification"]["eligibility_status"]
            actual = await mcp.tool(
                "evaluate_eligibility", opportunity_id=key, profile_id="third_year"
            )
            assert actual["decision"] == "NEEDS_VERIFICATION", actual
            assert actual["scope"] == "official_snapshot_only", actual
    if notice_path is not None:
        for query in ("Government", "안산병원", "동두천수도지사", "에몬스", "운해장학"):
            found = await mcp.tool("search_opportunities", keyword=query)
            assert len(found["items"]) == 1 and found["items"][0]["id"] in official_ids, query
    return fixtures, official_ids


async def verify_legacy_engines(mcp, fixtures, official_ids):
    for case, profile, decision in (
        ("living", "third_year", "ELIGIBLE"),
        ("living", "missing_academics", "NEEDS_VERIFICATION"),
        ("excluded", "first_year", "ELIGIBLE"),
        ("excluded", "third_year", "INELIGIBLE"),
    ):
        result = await mcp.tool(
            "evaluate_eligibility", opportunity_id=fixtures[case], profile_id=profile
        )
        assert result["decision"] == decision and result["scope"] == "synthetic_demo", result
    ranks = [await mcp.tool("recommend_opportunities", profile_id="third_year") for _ in range(4)]
    assert ranks[0]["eligible"][0] == fixtures["living"] and ranks.count(ranks[0]) == 4
    assert not set(ranks[0]["eligible"]).intersection(official_ids)
    first_year = await mcp.tool("recommend_opportunities", profile_id="first_year")
    assert first_year["eligible"][0] == fixtures["excluded"], first_year
    funding = await mcp.tool(
        "compare_funding",
        opportunity_ids=[fixtures[case] for case in ("living", "work", "missing")],
        profile_id="third_year",
    )
    assert len(funding["combinations"]) == 4 and funding["guaranteed_payout_krw"] is None
    start = await mcp.tool(
        "prepare_application", opportunity_id=fixtures["living"], availability_id="enough_time"
    )
    assert start["draft_validation"]["facts_verified"] is True and len(start["schedule"]) == 3
    short = await mcp.tool(
        "prepare_application", opportunity_id=fixtures["living"], availability_id="short_window"
    )
    assert not short["schedule"] and short["unscheduled_tasks"]


async def verify_unsafe_requests(mcp, fixtures, project):
    sample = fixtures["living"]
    await mcp.tool("get_profile", reject=True)
    await mcp.tool(
        "get_opportunity_evidence", reject=True, opportunity_id=sample, action="extraction_task"
    )
    await mcp.tool("get_opportunity", reject=True, opportunity_id="0" * 32)
    await mcp.tool("recommend_opportunities", reject=True, profile_id=CANARY)
    await mcp.tool(
        "evaluate_eligibility",
        reject=True,
        profile_id="third_year",
        opportunity_id=sample,
        additional_profile_data=CANARY,
    )
    url = next(iter(OFFICIAL_FACTS))
    data = {
        "id": sample,
        "official_url": url,
        "title": CANARY,
        "evidence": {
            "eligibility": {"value": CANARY, "quote": CANARY, "locator": CANARY, "url": CANARY},
            "deadline_at": {"value": CANARY, "quote": CANARY, "status": CANARY},
        },
    }
    for name in ("get_opportunity", "get_opportunity_evidence"):
        projected = project(name, data)
        assert projected is not None and CANARY not in json.dumps(projected), name
    assert (
        project("get_opportunity", {**data, "official_url": "https://unreviewed.example"}) is None
    )


def verify_demo_packet(packet, draft_kinds):
    assert packet["synthetic"] is True and packet["review_status"] == "user_review_required"
    assert len(packet["questions"]) == 2
    for question in packet["questions"]:
        limits = question["length"]
        assert question["answer"] and limits["maximum"] and not limits["review"], question
        assert all(limits["current"][key] <= cap for key, cap in limits["maximum"].items())
    assert {item["kind"] for item in packet["drafts"]} == draft_kinds
    for draft in packet["drafts"]:
        text = " ".join(block["text"] for block in draft["blocks"])
        assert packet["company"] in text and packet["role"] in text, draft["kind"]
    files = packet["files"]
    assert files["status"] == "generated_ephemerally" and files["download_supported"] is False
    assert {(item["kind"], item["format"]) for item in files["records"]} == {
        (kind, extension) for kind in draft_kinds for extension in ("docx", "pdf")
    }
    for item in files["records"]:
        assert set(item) == {"kind", "format", "sha256", "size_bytes"}
        assert item["size_bytes"] > 0 and len(item["sha256"]) == 64
    writing = packet["writing"]
    assert writing["native_skill_executed"] is False
    assert writing["model_used_guidance"] == "unverified"
    routes = {item["kind"]: item for item in writing["routes"]}
    assert routes["cover_letter"]["skill"] == "im-poet"
    assert routes["resume"]["intensity"] == "light"


async def verify_demo(mcp, second):
    first_scenario, second_scenario = "quality_engineer", "customer_support"
    draft_kinds = {"cover_letter", "experience", "portfolio", "resume"}
    first, other = await asyncio.gather(
        mcp.tool("prepare_application_demo", scenario=first_scenario),
        second.tool("prepare_application_demo", scenario=second_scenario),
    )
    for packet in (first, other):
        verify_demo_packet(packet, draft_kinds)
    assert first["portfolio_sha256"] == other["portfolio_sha256"]
    for field in ("notice_sha256", "company", "role"):
        assert first[field] != other[field]
    assert [row["experience"] for row in first["questions"]] == [
        "결제 API 릴리스 점검",
        "장애 재현 자동화",
    ]
    assert [row["experience"] for row in other["questions"]] == [
        "지원 창구 분류",
        "이용 안내문 접근성 점검",
    ]
    assert first["writing"]["guidance_sha256"] == other["writing"]["guidance_sha256"]
    draft_hash = first["writing"]["draft_sha256"]
    assert draft_hash != other["writing"]["draft_sha256"]
    phrases = {
        row["field"]: row
        for row in first["writing"]["editable_phrases"]
        if row["kind"] == "cover_letter" and row["question_id"] == first["questions"][0]["id"]
    }

    def edit(field, old, new):
        phrase = phrases[field]
        assert old in phrase["text"]
        return {"id": phrase["id"], "text": phrase["text"].replace(old, new)}

    proposed = [
        edit("action", "하였습니다", "했습니다"),
        edit("individual_result", "12건", "99건"),
        edit("team_result", "팀은", "저는"),
    ]
    response = await mcp.tool(
        "review_demo_writing", scenario=first_scenario, draft_sha256=draft_hash, edits=proposed
    )
    assert response["applied"] is False and response["user_review_required"] is True
    outcomes = {row["id"]: row for row in response["edits"]}
    assert outcomes[proposed[0]["id"]]["accepted_text"] == proposed[0]["text"]
    assert all("accepted_text" not in outcomes[row["id"]] for row in proposed[1:])
    date_attempt = await mcp.tool(
        "review_demo_writing",
        scenario=first_scenario,
        draft_sha256=draft_hash,
        edits=[
            {
                "id": proposed[0]["id"],
                "text": phrases["action"]["text"] + " 2026년 1월까지 수행했습니다.",
            }
        ],
    )
    assert date_attempt["edits"][0]["disposition"] == "rejected"
    assert "accepted_text" not in date_attempt["edits"][0]
    long_text = phrases["action"]["text"] + " 가나다" * 100
    unsafe = await mcp.tool(
        "review_demo_writing",
        scenario=first_scenario,
        draft_sha256=draft_hash,
        edits=[{"id": proposed[0]["id"], "text": long_text}],
    )
    assert "accepted_text" not in unsafe["edits"][0]
    await second.tool(
        "review_demo_writing",
        reject=True,
        scenario=second_scenario,
        draft_sha256=draft_hash,
        edits=proposed,
    )
    await mcp.tool("prepare_application_demo", reject=True, scenario=first_scenario, profile=CANARY)
    await mcp.tool("prepare_application_demo", reject=True, scenario=CANARY)
    mcp.failures_verified += second.failures_verified
    for name, times in second.latencies.items():
        mcp.latencies[name].extend(times)
    return {
        "scenarios": 2,
        "shared_synthetic_portfolio": True,
        "documents_rendered": sum(len(packet["files"]["records"]) for packet in (first, other)),
        "questions_checked": sum(len(packet["questions"]) for packet in (first, other)),
        "cross_scenario_proposal_rejected": True,
        "fact_preserving_changes_accepted": 1,
        "unverified_changes_kept_out": 4,
        "native_skill_or_model_guidance_execution": "NOT_TESTED",
        "builder_file_download": "NOT_TESTED",
    }


async def verify(gateway, seed, project, extra_tools, notices):
    with tempfile.TemporaryDirectory(prefix="chiron-builder-v040-core-") as tmp:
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
                transport = httpx.ASGITransport(app=gateway(app, data), client=("192.0.2.2", 45000))
                async with httpx.AsyncClient(
                    transport=transport,
                    base_url="https://chiron-demo.example",
                    headers={"Accept": "application/json, text/event-stream"},
                ) as http:
                    await ingress_checks(http)
                    mcp = McpProbe(http)
                    protocol = await mcp.start()
                    names = await discovery(mcp, extra_tools)
                    fixtures, official_ids = await verify_catalog(mcp, notices)
                    await verify_legacy_engines(mcp, fixtures, official_ids)
                    await verify_unsafe_requests(mcp, fixtures, project)
                    demo = None
                    if extra_tools >= COPILOT_TOOLS:
                        async with httpx.AsyncClient(
                            transport=transport,
                            base_url="https://chiron-demo.example",
                            headers={"Accept": "application/json, text/event-stream"},
                        ) as independent:
                            second = McpProbe(independent)
                            await second.start()
                            demo = await verify_demo(mcp, second)
        finally:
            data.chmod(0o755)
            db.chmod(0o644)
        assert hashlib.sha256(db.read_bytes()).hexdigest() == before
        assert {path.name for path in data.iterdir()} == {"public.sqlite3"}
    assert mcp.latencies.keys() >= LEGACY_TOOLS
    return {
        "core_version": chiron.__version__,
        "transport": "Streamable HTTP via in-process ASGI",
        "vendor_ingress": "NOT_TESTED",
        "protocol": protocol,
        "legacy_tools_tested": sorted(LEGACY_TOOLS),
        "legacy_input_schema_and_annotations_sha256": LEGACY_CONTRACT_SHA256,
        "application_copilot": demo,
        "additional_tools_discovered": sorted(names - LEGACY_TOOLS),
        "successful_calls": sum(map(len, mcp.latencies.values())),
        "rejected_calls": mcp.failures_verified,
        "synthetic_notices": len(fixtures),
        "official_notices": len(official_ids),
        "frozen_database_unchanged": True,
        "private_database_created": False,
        "unreviewed_content_markers_removed": True,
        "untrusted_origin_status": 403,
        "personal_path_status": 404,
        "mcp_latency_ms": {
            name: {
                "calls": len(samples),
                "median": round(median(samples), 2),
                "max": round(max(samples), 2),
            }
            for name, samples in sorted(mcp.latencies.items())
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gateway", default="managed:ManagedIngress")
    parser.add_argument("--seed", default="seed:seed")
    parser.add_argument("--projection", default="contest_output:safe_result")
    parser.add_argument("--extra-tool", action="append", default=[])
    parser.add_argument("--notices", type=Path)
    parser.add_argument("--wheel", type=Path, required=True)
    args = parser.parse_args()
    assert hashlib.sha256(args.wheel.read_bytes()).hexdigest() == WHEEL_SHA256
    installed = Path(chiron.__file__).resolve()
    assert installed.is_relative_to(Path(sysconfig.get_path("purelib")).resolve()), installed
    assert chiron.__version__ == "0.4.0", chiron.__version__

    def load(spec):
        module, attr = spec.split(":", 1)
        return getattr(importlib.import_module(module), attr)

    report = asyncio.run(
        verify(
            load(args.gateway),
            load(args.seed),
            load(args.projection),
            set(args.extra_tool),
            args.notices,
        )
    )
    print(json.dumps({**report, "published_wheel_sha256": WHEEL_SHA256}, indent=2))


if __name__ == "__main__":
    main()
