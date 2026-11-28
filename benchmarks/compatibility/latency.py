"""Measure real installed stdio initialization and local public searches against the release sample."""

import argparse
import asyncio
import json
import math
import os
import platform
import sys
from importlib.metadata import version
from pathlib import Path
from statistics import median
from time import perf_counter


def summary(data):
    samples = sorted(data)
    return {
        "n": len(samples),
        "median_ms": round(median(samples), 3),
        "p95_nearest_rank_ms": round(samples[math.ceil(0.95 * len(samples)) - 1], 3),
    }


async def measure(python: Path, data: Path):
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    init, searches = [], []
    params = StdioServerParameters(
        command=str(python),
        args=["-I", "-m", "chiron", "--data-dir", str(data.resolve()), "mcp", "--collection"],
        env={"CHIRON_FREEZE": "1", "PYTHONUTF8": "1"},
    )
    for _ in range(5):
        start = perf_counter()
        with anyio.fail_after(60), open(os.devnull, "w") as errors:
            async with (
                stdio_client(params, errlog=errors) as (read, write),
                ClientSession(read, write) as session,
            ):
                handshake = await session.initialize()
                init.append(1000 * (perf_counter() - start))
                coverage = await session.call_tool("get_coverage", {})
                if (
                    coverage.isError
                    or coverage.structuredContent["stored_unique_opportunities"] != 218
                ):
                    raise ValueError("Expected the 218-record public release sample")
                for _call in range(5):
                    start = perf_counter()
                    result = await session.call_tool(
                        "search_opportunities", {"keyword": "장학", "limit": 3}
                    )
                    searches.append(1000 * (perf_counter() - start))
                    if result.isError or not result.structuredContent["items"]:
                        raise ValueError("Expected public Korean search results")
    rss = None
    if sys.platform == "darwin" or sys.platform.startswith("linux"):
        import resource

        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        rss = peak if sys.platform == "darwin" else peak * 1024
    return {
        "os": platform.platform(),
        "machine": platform.machine(),
        "probe_python": platform.python_version(),
        "sdk": version("mcp"),
        "server_version": handshake.serverInfo.version,
        "protocol": handshake.protocolVersion,
        "mode": "installed_public_stdio_with_dated_sample",
        "stored_records": 218,
        "process_spawn_through_initialize": summary(init),
        "korean_search_three_results": summary(searches),
        "peak_server_child_rss_bytes": rss,
        "paid_api_calls": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-python", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(asyncio.run(measure(args.server_python, args.data_dir)), indent=2)
    if args.output:
        args.output.write_text(report + "\n", encoding="utf-8")
    print(report)
