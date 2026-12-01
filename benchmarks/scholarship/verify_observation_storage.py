"""Replay a local Inha development input through ingestion, SQLite and public MCP stdio."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from chiron.service import Chiron  # noqa: E402


async def run(cases, directory):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    references = {}
    items, details = [], []
    source_id = "inha-scholarship"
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
        details.append({"notice": item | {"content": text}})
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
        args=[str(ROOT / "run_chiron.py"), "--data-dir", str(directory), "mcp", "--collection"],
    )
    counts = Counter()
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
                    if (
                        ev["status"] != "PARTIAL"
                        or not ev.get("content_sha256")
                        or not ev.get("quote")
                        or not ev.get("observed_at")
                        or ev.get("url") != row["official_url"]
                        or not ev["method"].startswith("legacy-inha-numbered-text-excerpt")
                    ):
                        raise ValueError(f"Unbound or overclaimed {key} evidence")
                    counts[key] += 1
            return {
                "public_tools_listed": len(tools),
                "public_records_found": len(rows),
                "sqlite_matches_stdio_evidence": len(rows),
                "partial_fields_returned": dict(counts),
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    data = args.input.read_bytes()
    # Holds only public, pre-redacted captures. This command never opens an existing CHIRON DB.
    cases = json.loads(data)["cases"]
    with tempfile.TemporaryDirectory() as directory:
        result = asyncio.run(run(cases, Path(directory)))
    print(json.dumps({"input_sha256": hashlib.sha256(data).hexdigest(), **result}, indent=2))


if __name__ == "__main__":
    main()
