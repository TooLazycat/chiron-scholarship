"""Replay a local Inha development input through ingestion, SQLite and public MCP stdio."""

import argparse
import asyncio
import hashlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


async def run(cases, directory, engine_root, metadata=None):
    sys.path.insert(0, str(engine_root / "src"))
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    from chiron.service import Chiron

    references = {}
    items, details = [], []
    source_id = "inha-scholarship"
    upstream = {r["id"]: r for r in metadata or []}
    if metadata is not None and (
        len(metadata) != len(upstream) or set(upstream) != {row["id"] for row in cases}
    ):
        raise ValueError("Metadata must describe the same unique development notices")
    for case in cases:
        title, separator, text = case["body"].partition("\n")
        if not separator or title != case["title"] or case["id"] in references:
            raise ValueError("Expected separate matching title and unique connector notice IDs")
        references[case["id"]] = case["official_url"]
        item = {
            "id": case["id"],
            "category": "SCHOLARSHIP",
            "source": source_id,
            "url": case["official_url"],
            "title": title,
        }
        items.append(item)
        extra = upstream.get(case["id"], {})
        if extra and any(extra.get(key) != value for key, value in item.items()):
            raise ValueError("Structured provider metadata does not match the notice")
        details.append({"notice": item | extra | {"content": text}})
    if not references or len(references) > 100 or len(set(references.values())) != len(references):
        raise ValueError("Use a bounded development panel with distinct official URLs")
    manifest = json.loads(
        Path(__file__).with_name("development-observations.rc3.json").read_text(encoding="utf-8")
    )
    expected = {
        n["id"]: (n["url"], n["title"])
        for n in manifest["notices"]
        if n["provenance"]["method"] == "inha_mcp_detail"
    }
    if {row["id"]: (row["url"], row["title"]) for row in items} != expected:
        raise ValueError("Use the designated Inha development panel")
    store = Chiron(directory)
    store.ingest(
        "inha",
        {
            "registry": {
                "sources": [
                    {
                        "id": source_id,
                        "name": "인하대학교 장학공지",
                        "official_url": items[0]["url"],
                    }
                ]
            },
            "recent": {"checked_sources": [source_id], "notices": items},
            "details": details,
        },
        mode="fixture",
    )
    server = StdioServerParameters(
        command=sys.executable,
        args=[
            str(engine_root / "run_chiron.py"),
            "--data-dir",
            str(directory),
            "mcp",
            "--collection",
        ],
    )
    counts = {}
    conflicts = []
    calendar = []
    external_ids = {url: key for key, url in references.items()}
    with open(os.devnull, "w") as errlog:
        async with (
            stdio_client(server, errlog=errlog) as channels,
            ClientSession(*channels) as client,
        ):
            await client.initialize()
            tools = (await client.list_tools()).tools
            result = await client.call_tool(
                "search_opportunities", {"category": "scholarship", "limit": 100}
            )
            if result.isError:
                raise RuntimeError("MCP search failed")
            rows = result.structuredContent["items"]
            if {x["official_url"] for x in rows} != set(references.values()):
                raise ValueError("Stored opportunity identities disagree with replay input")
            for row in rows:
                reply = await client.call_tool(
                    "get_opportunity_evidence", {"opportunity_id": row["id"]}
                )
                if reply.isError:
                    raise RuntimeError("MCP evidence lookup failed")
                fields = reply.structuredContent["evidence"]
                if fields != store.public.get(row["id"])["evidence"]:
                    raise ValueError("Disk and stdio disagree")
                for key in ("deadline_at", "starts_at", "eligibility", "support_amount"):
                    ev = fields.get(key)
                    if ev is None or ev.get("value") is None:
                        if ev is not None and ev["status"] != "UNVERIFIED":
                            raise ValueError("Missing field marked as confirmed")
                        continue
                    if not ev.get("observed_at") or ev.get("url") != row["official_url"]:
                        raise ValueError("Missing source or observation time")
                    excerpt = ev["method"].startswith("legacy-inha-numbered-text-excerpt")
                    if excerpt and (
                        not ev.get("content_sha256")
                        or not ev.get("quote")
                        or ev["status"] == "VERIFIED"
                    ):
                        raise ValueError("Unbound or overclaimed transcript evidence")
                    if metadata is None and (not excerpt or ev["status"] != "PARTIAL"):
                        raise ValueError("Unexpected provider data in body-only replay")
                    counts.setdefault(key, Counter())[ev["status"]] += 1
                    if key in {"starts_at", "deadline_at"}:
                        calendar.append(
                            {
                                "id": external_ids[row["official_url"]],
                                "field": key,
                                "value": ev["value"],
                                "precision": ev["precision"],
                                "status": ev["status"],
                            }
                        )
                    if ev["status"] == "CONFLICT":
                        # Only public IDs and calendar values leave this process.
                        alternate = fields.get(key + "_alternative_2")
                        if alternate and not (
                            alternate.get("quote") and alternate.get("content_sha256")
                        ):
                            raise ValueError("Unbound conflicting excerpt")
                        conflicts.append(
                            {
                                "id": external_ids[row["official_url"]],
                                "field": key,
                                "primary": ev["value"],
                                "alternative": (alternate or {}).get("value"),
                            }
                        )
            return {
                "public_tools_listed": len(tools),
                "public_records_found": len(rows),
                "sqlite_matches_stdio_evidence": len(rows),
                "fields_by_status": counts,
                "calendar_conflicts": conflicts,
                "calendar_observations": calendar,
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--engine-root", type=Path, default=ROOT)
    parser.add_argument(
        "--date-metadata", type=Path, help="Matching redacted provider date metadata"
    )
    args = parser.parse_args()
    start = time.monotonic()
    engine_root = args.engine_root.resolve()
    metadata = args.date_metadata.read_bytes() if args.date_metadata else None
    data = args.input.read_bytes()
    # Holds only public, pre-redacted captures. This command never opens an existing CHIRON DB.
    cases = json.loads(data)["cases"]
    with tempfile.TemporaryDirectory() as directory:
        result = asyncio.run(
            run(cases, Path(directory), engine_root, json.loads(metadata) if metadata else None)
        )
    result.update(
        engine_revision=subprocess.check_output(
            ["git", "-C", str(engine_root), "rev-parse", "HEAD"], text=True
        ).strip(),
        script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        elapsed_seconds=round(time.monotonic() - start, 6),
        recorded_at_utc=datetime.now(UTC).isoformat(),
        os=platform.system(),
        python=platform.python_version(),
        mode="fixture",
        model_calls=0,
        model_cost_usd=0,
    )
    if metadata:
        result["metadata_sha256"] = hashlib.sha256(metadata).hexdigest()
    print(json.dumps({"input_sha256": hashlib.sha256(data).hexdigest(), **result}, indent=2))


if __name__ == "__main__":
    main()
