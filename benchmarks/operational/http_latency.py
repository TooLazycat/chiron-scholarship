"""Time real SDK HTTP initialization and tool calls in ASGI with a 218-notice fixture."""

import argparse
import asyncio
import json
import math
import platform
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def distribution(samples):
    return {
        "n": len(samples),
        "p50_ms": round(statistics.median(samples), 3),
        "p95_ms": round(sorted(samples)[math.ceil(0.95 * len(samples)) - 1], 3),
    }


async def measure(folder):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    from chiron.integrations.remote_mcp import create_app
    from chiron.sample import initialize

    initialize(folder)
    hello_times, search_times = [], []
    base = "http://127.0.0.1:8787"
    app = create_app(folder)
    async with (
        asyncio.timeout(90),
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), trust_env=False) as http,
    ):
        for _ in range(5):
            start = time.perf_counter_ns()
            async with (
                streamable_http_client(base + "/mcp", http_client=http) as (reader, writer, _sid),
                ClientSession(reader, writer) as session,
            ):
                hello = await session.initialize()
                hello_times.append((time.perf_counter_ns() - start) / 1e6)
                coverage = await session.call_tool("get_coverage", {})
                if (
                    coverage.isError
                    or coverage.structuredContent["stored_unique_opportunities"] != 218
                ):
                    raise ValueError("Expected isolated 218-notice public database")
                for _query in range(5):
                    start = time.perf_counter_ns()
                    response = await session.call_tool(
                        "search_opportunities", {"keyword": "장학", "limit": 3}
                    )
                    elapsed = (time.perf_counter_ns() - start) / 1e6
                    if response.isError or len(response.structuredContent["items"]) != 3:
                        raise ValueError("Search did not return the three reference notices")
                    search_times.append(elapsed)
    return {
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "transport": "asgi_in_process",
        "scope": "Warm application, new SDK client per session. Includes JSON/ASGI dispatch. Excludes process spawn, sockets and TLS.",
        "server_version": hello.serverInfo.version,
        "negotiated_protocol": hello.protocolVersion,
        "sdk": version("mcp"),
        "python": platform.python_version(),
        "os": platform.platform(),
        "public_opportunities": 218,
        "initialize": distribution(hello_times),
        "korean_search_after_coverage": distribution(search_times),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="chiron-asgi-metrics-") as directory:
        report = asyncio.run(measure(Path(directory)))
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
