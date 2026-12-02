"""Verify classification and ranked IDs in the CLI and real stdio using generated users."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "benchmarks/operational"))
import decision_retrieval as panel  # noqa: E402

BASE = "13a8d814a75d58b34c5c038f580eb86c543a6747"


def compact(report):
    return {
        "ids": [r["opportunity"]["id"] for r in report["items"]],
        "eligible": report["eligible"],
    }


async def capture(engine, root, grant, cases):
    env = {
        "PATH": os.defpath,
        "HOME": str(root),
        "CHIRON_TOKEN_FILE": str(grant),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    cli = [sys.executable, "-IB", str(engine / "run_chiron.py"), "--data-dir", str(root)]
    server = StdioServerParameters(
        command=sys.executable, args=[*cli[1:], "mcp", "--personal"], env=env
    )
    results = {}
    async with stdio_client(server) as streams, ClientSession(*streams) as mcp:
        await mcp.initialize()
        for mode, keyword in cases:
            args = {"mode": mode, "keyword": keyword, "limit": 5}
            wire = await mcp.call_tool("recommend_opportunities", args)
            if wire.isError:
                raise ValueError("MCP rejected the tested mode")
            direct = compact(
                json.loads(
                    subprocess.check_output(
                        [*cli, "recommend", "--mode", mode, "--keyword", keyword, "--limit", "5"],
                        env=env,
                    )
                )
            )
            if direct != compact(wire.structuredContent):
                raise ValueError("CLI and MCP ordered IDs differ")
            results[mode + "/" + keyword] = direct
    return results


def run(engine, baseline):
    sys.path.insert(0, str(engine / "src"))
    from chiron.service import Chiron

    cases = [("ranked", ""), ("eligibility", "")]
    if baseline:
        subprocess.run(["git", "diff", "--quiet", BASE, "--", "src"], cwd=engine, check=True)
    else:
        cases.extend([("semantic", ""), ("semantic", "희귀망원경")])
    data, gold = panel.load(panel.FIXTURE), panel.load(panel.GOLD)
    if gold["partition"] != "synthetic":
        raise ValueError("Expected authored fixture panel")
    totals = {
        mode + "/" + query: {
            "expected_eligible": 0,
            "true_eligible": 0,
            "false_eligible": 0,
            "other": 0,
            "total_returned": 0,
        }
        for mode, query in cases
    }
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        app = Chiron(directory)
        panel.seed(app, "original", data)
        with app.public.recommendation_pool() as (rows, _):
            by_url = {row["official_url"]: row["id"] for row in rows}
        ids = {row["id"]: by_url[row["official_url"]] for row in data["cases"]}
        for actor, profile in data["synthetic_profiles"].items():
            owner = app.memory.create_account()["token"]
            app.memory.put_profile(owner, profile)
            grant = directory / (actor + ".token")
            app.memory.grant_client(owner, "study", "read_only", grant)
            outputs = asyncio.run(capture(engine, directory, grant, cases))
            eligible = {
                ids[row["id"]] for row in gold["cases"] if row["decisions"][actor] == "ELIGIBLE"
            }
            for key, report in outputs.items():
                target = set() if key.endswith("/희귀망원경") else eligible
                given = set(report["eligible"])
                values = totals[key]
                values["expected_eligible"] += len(target)
                values["other"] += len(ids) - len(target)
                values["true_eligible"] += len(target & given)
                values["false_eligible"] += len(given - target)
                values["total_returned"] += len(report["ids"])
    return {
        "profiles": len(data["synthetic_profiles"]),
        "postings": len(data["cases"]),
        "input_sha256": panel.digest(panel.FIXTURE.read_bytes()),
        "synthetic_gold_sha256": panel.digest(panel.GOLD.read_bytes()),
        "ordered_cli_stdio_agreement": True,
        "mode_queries": totals,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.engine.resolve(), args.baseline), ensure_ascii=False, indent=2))
