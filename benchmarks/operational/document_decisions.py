"""Compare the frozen RC5 development panel through a real local, read-only MCP client."""

import argparse
import asyncio
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PANEL = ROOT / "verification/v030rc5/experiment"
INPUT = PANEL / "development.inputs.json"
GOLD = PANEL / "development.gold.json"


def load(path):
    return json.loads(path.read_bytes())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def serve(engine, actor):
    sys.path[:0] = [str(engine / "src"), str(ROOT)]
    from benchmarks.scholarship.adaptive_study import load_notices
    from chiron.integrations.mcp_server import create_mcp
    from chiron.service import Chiron

    data = load(INPUT)
    with tempfile.TemporaryDirectory(prefix="chiron-document-mcp-") as scratch:
        root = Path(scratch)
        service = Chiron(root)
        load_notices(data, service.public)
        owner = service.memory.create_account()["token"]
        profile = dict(data["synthetic_profiles"][actor])
        financial = profile.pop("financial_context", {})
        if financial:
            service.memory.put_financial_context(
                owner, financial, confirmed=True, expected_version=0, profile_patch=profile
            )
        elif profile:
            service.memory.put_profile(owner, profile)
        grant = root / "readonly.token"
        service.memory.grant_client(owner, "document-study", "read_only", grant)
        create_mcp(service, grant.read_text().strip(), collection=True).run(transport="stdio")


async def capture(engine):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from benchmarks.scholarship.adaptive_study import source_digest

    inputs, gold = load(INPUT), load(GOLD)
    assert gold["partition"] in {"development", "synthetic"}
    expected = {r["id"]: r["decisions"] for r in gold["cases"]}
    profiles = inputs["synthetic_profiles"]
    revision = subprocess.check_output(
        ["git", "-C", engine, "rev-parse", "HEAD"], text=True
    ).strip()
    results, errors = {}, []
    for actor in profiles:
        command = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(__file__).resolve()), "--engine", str(engine), "--serve", actor],
        )
        async with stdio_client(command) as streams, ClientSession(*streams) as session:
            await session.initialize()
            for case in inputs["cases"]:
                key = hashlib.sha256(case["official_url"].encode()).hexdigest()[:32]
                response = await session.call_tool(
                    "check_opportunity_eligibility", {"opportunity_id": key}
                )
                if response.isError or not response.structuredContent:
                    raise ValueError("Missing eligibility result: " + case["id"])
                result = response.structuredContent
                if result["id"] != key or result["official_url"] != case["official_url"]:
                    raise ValueError("Different official notice returned")
                decision = result["eligibility"]["decision"]
                results.setdefault(case["id"], {})[actor] = decision
                if decision != expected[case["id"]][actor]:
                    errors.append(
                        {
                            "case": case["id"],
                            "profile": actor,
                            "expected": expected[case["id"]][actor],
                            "actual": decision,
                        }
                    )
    pairs = [(pred, expected[c][a]) for c, people in results.items() for a, pred in people.items()]
    return {
        "product_commit": revision,
        "src_sha256": source_digest(engine),
        "input_sha256": sha(INPUT),
        "gold_sha256": sha(GOLD),
        "transport": "MCP stdio SDK, direct tool calls",
        "sessions": len(profiles),
        "calls": len(pairs),
        "decisions": results,
        "mismatches": errors,
        "correct": sum(p == g for p, g in pairs),
        "eligible_recall": [
            sum(p == g == "ELIGIBLE" for p, g in pairs),
            sum(g == "ELIGIBLE" for _, g in pairs),
        ],
        "false_eligible": [
            sum(p == "ELIGIBLE" and p != g for p, g in pairs),
            sum(g != "ELIGIBLE" for _, g in pairs),
        ],
        "false_ineligible": [
            sum(p == "INELIGIBLE" and p != g for p, g in pairs),
            sum(g != "INELIGIBLE" for _, g in pairs),
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--serve")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.serve:
        serve(args.engine.resolve(), args.serve)
    elif args.output:
        sys.path.insert(0, str(ROOT))
        report = asyncio.run(capture(args.engine.resolve()))
        with args.output.open("x", encoding="utf-8") as out:
            json.dump(report, out, indent=2, ensure_ascii=False)
            out.write("\n")
    else:
        parser.error("--output is required")
