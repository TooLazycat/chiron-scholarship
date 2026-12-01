"""Compare eligibility and returned recommendations through the installed MCP SDK on fixed data."""

import argparse
import asyncio
import base64
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime
from functools import partial
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "benchmarks/scholarship/gate.synthetic.inputs.json"
GOLD = ROOT / "benchmarks/scholarship/gate.synthetic.gold.json"
OBS = ROOT / "benchmarks/scholarship/development-observations.rc3.json"
OFFICIAL = {"inha-scholarship:46184", "inha-scholarship:46229"}
AS_OF = "2026-12-01T09:00:00+00:00"
WINDOW = "신청기간: 2026-11-23 09:00 ~ 2026-12-22 18:00"


def load(path):
    return json.loads(path.read_bytes())


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def source_fingerprint(engine):
    src = engine / "src/chiron"
    return digest(
        b"".join(
            f.relative_to(src).as_posix().encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest()
            for f in sorted(src.rglob("*.py"))
        )
    )


def panel_rows():
    return [r for r in load(OBS)["notices"] if r["id"] in OFFICIAL]


def seed(chiron, panel, data):
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.extraction import extract_attachment, extract_detail
    from chiron.core import Health, Record, Scan, Source

    source = Source(
        "fixture:gate",
        "합성 자격 평가",
        "external",
        "https://example.edu/",
        "fixture",
        official=True,
    )
    records = []
    for row in data["cases"]:
        url = row["official_url"]
        item = Record(row["id"], url, row["title"], ("scholarship",), url)
        raw = row["body"]
        content_type = row.get("content_type", "text/plain")
        if panel == "published_window":
            if content_type == "text/html":
                raw = raw.replace("</body>", f"<p>{WINDOW}</p></body>")
            else:
                raw += "\n" + WINDOW
        item = extract_detail(item, raw, source=source, content_type=content_type).record
        for attachment in row.get("attachments", []):
            doc = parse_attachment(
                base64.b64decode(attachment["bytes_b64"], validate=True),
                filename=attachment["filename"],
            )
            item = extract_attachment(item, doc, url=attachment["url"], source=source).record
        records.append(item)
    chiron.public.apply(
        [
            Scan(
                source,
                Health.WORKING,
                AS_OF,
                tuple(records),
                listing_parsed=True,
                details_checked=len(records),
                mode="fixture",
            )
        ]
    )


def serve(engine, panel, actor):
    sys.path[:0] = [str(engine / "src"), str(engine / "scripts")]
    from prepare_scholarship_data import import_official

    from chiron.integrations.mcp_server import create_mcp
    from chiron.scholarship_demo import FINANCIAL, PROFILE
    from chiron.service import Chiron

    with TemporaryDirectory(prefix="chiron-decision-") as tmp:
        path = Path(tmp)
        service = Chiron(path)
        owner = service.memory.create_account()["token"]
        if panel == "official_t5":
            import_official(path, load(OBS) | {"notices": panel_rows()})
            service.memory.put_financial_context(
                owner, FINANCIAL, confirmed=True, expected_version=0, profile_patch=PROFILE
            )
        else:
            data = load(FIXTURE)
            seed(service, panel, data)
            service.memory.put_profile(owner, data["synthetic_profiles"][actor])
        grant = path / "study.token"
        service.memory.grant_client(owner, "study", "read_only", grant)
        for name in ("scholarships", "verify_eligibility", "recommendations"):
            setattr(
                service, name, partial(getattr(service, name), clock=datetime.fromisoformat(AS_OF))
            )
        create_mcp(service, grant.read_text().strip(), collection=True).run(transport="stdio")


async def measure(engine, panel, actor, rows):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve()), "--engine", str(engine), "--serve", panel, actor],
    )
    # All URLs in the two pinned panels are already canonical; synthetic IDs are never reused as DB IDs.
    keys = {digest((r.get("url") or r["official_url"]).encode())[:32]: r["id"] for r in rows}
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        elapsed = []

        async def call(tool, **kwargs):
            start = perf_counter()
            result = await session.call_tool(tool, kwargs)
            elapsed.append(round((perf_counter() - start) * 1000, 2))
            if result.isError:
                raise RuntimeError(f"{tool} failed on {panel}: {result.content[0].text}")
            return result.structuredContent

        decisions = {}
        t5 = []
        for key, label in keys.items():
            report = await call("check_opportunity_eligibility", opportunity_id=key)
            ev = report["eligibility"]
            decisions[label] = ev["decision"]
            if panel == "official_t5":
                evidence = ev.get("evidence") or {}
                clar = ev.get("clarification") or {}
                t5.append(
                    {
                        "notice": label,
                        "decision": ev["decision"],
                        "linked_excerpt": bool(
                            evidence.get("quote") and evidence.get("url") == report["official_url"]
                        ),
                        "source_checks": clar.get("source_checks", []),
                        "user_question_count": len(clar.get("user_questions", [])),
                        "legacy_unconfirmed_count": len(ev["unconfirmed_conditions"]),
                    }
                )
        if panel == "official_t5":
            return {"notices": t5, "mcp_calls": len(elapsed), "tool_elapsed_ms": elapsed}
        recommendations = await call("recommend_opportunities", mode="eligibility")
        ranked = await call("recommend_opportunities")
        scholarships = await call("find_scholarships")
        return {
            "decisions": decisions,
            "ranked_confirmed": sorted(keys[i] for i in ranked["eligible"]),
            "recommend_confirmed": sorted(keys[i] for i in recommendations["eligible"]),
            "recommend_potential": sorted(keys[i] for i in recommendations["needs_verification"]),
            "scholarship_groups": {
                g: sorted(keys[r["id"]] for r in scholarships[g])
                for g in ("eligible", "needs_verification", "excluded", "loans")
            },
            "mcp_calls": len(elapsed),
            "tool_elapsed_ms": elapsed,
        }


async def run(engine):
    before = source_fingerprint(engine)
    data, gold = load(FIXTURE), load(GOLD)
    assert gold["partition"] == "synthetic"
    positives = {
        (a, r["id"]) for r in gold["cases"] for a, v in r["decisions"].items() if v == "ELIGIBLE"
    }
    panels = {}
    for name in ("original", "published_window"):
        res = {a: await measure(engine, name, a, data["cases"]) for a in data["synthetic_profiles"]}
        confirmed = {
            (a, k) for a, r in res.items() for k, v in r["decisions"].items() if v == "ELIGIBLE"
        }
        general = {(a, k) for a, r in res.items() for k in r["recommend_confirmed"]}
        ranked = {(a, k) for a, r in res.items() for k in r["ranked_confirmed"]}
        current = {(a, k) for a, r in res.items() for k in r["scholarship_groups"]["eligible"]}
        discoverable = current | {
            (a, k) for a, r in res.items() for k in r["scholarship_groups"]["needs_verification"]
        }
        panels[name] = {
            "profiles": res,
            "gold_eligible": len(positives),
            "gold_other": sum(len(row["decisions"]) for row in gold["cases"]) - len(positives),
            "eligibility_true_positive": len(confirmed & positives),
            "eligibility_false_positive": len(confirmed - positives),
            "general_recommendation_true_positive": len(general & positives),
            "general_recommendation_false_positive": len(general - positives),
            "default_ranked_true_positive": len(ranked & positives),
            "default_ranked_false_positive": len(ranked - positives),
            "scholarship_confirmed_and_window_true_positive": len(current & positives),
            "scholarship_confirmed_and_window_false_positive": len(current - positives),
            "scholarship_discoverable_true_positive": len(discoverable & positives),
        }
    t5 = await measure(engine, "official_t5", "study", panel_rows())
    if source_fingerprint(engine) != before:
        raise RuntimeError("Product sources changed while the measurement was running")
    return {
        "schema": "chiron.decision-retrieval/1",
        "engine_head": subprocess.check_output(
            ["git", "-C", str(engine), "rev-parse", "HEAD"], text=True
        ).strip(),
        "src_python_sha256": before,
        "case_public_db_ids": {
            r["id"]: digest(r["official_url"].encode())[:32] for r in data["cases"]
        },
        "development_inputs_sha256": digest(FIXTURE.read_bytes()),
        "synthetic_gold_sha256": digest(GOLD.read_bytes()),
        "official_observations_sha256": digest(OBS.read_bytes()),
        "official_ids": sorted(OFFICIAL),
        "runner_sha256": digest(Path(__file__).read_bytes()),
        "environment": {
            "os": platform.system(),
            "architecture": platform.machine(),
            "python": platform.python_version(),
            "mcp_sdk": version("mcp"),
        },
        "as_of": AS_OF,
        "mode": "real MCP stdio L2; isolated synthetic and official-excerpt databases",
        "model_calls": 0,
        "published_window_addition": WINDOW,
        "panels": panels,
        "official_t5": t5,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--serve", nargs=2, metavar=("PANEL", "SYNTHETIC_ACTOR"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.serve:
        serve(args.engine.resolve(), *args.serve)
    else:
        if not args.output or args.output.exists():
            parser.error("--output must name a new file")
        result = asyncio.run(run(args.engine.resolve()))
        with args.output.open("x", encoding="utf-8") as out:
            out.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
