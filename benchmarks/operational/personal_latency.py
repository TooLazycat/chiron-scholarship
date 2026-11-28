"""Measure installed CHIRON's private MCP recommendation latency with an isolated synthetic account."""

import argparse
import asyncio
import json
import math
import os
import platform
import statistics
import subprocess
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter


def run_installed(python, args, env, cwd):
    proc = subprocess.run([python, "-I", *args], cwd=cwd, env=env, capture_output=True, timeout=45)
    if proc.returncode:
        raise RuntimeError("Synthetic benchmark preparation failed")
    return json.loads(proc.stdout)


async def measure(python):
    import anyio
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    elapsed = []
    with tempfile.TemporaryDirectory(prefix="chiron-synthetic-recommendations-") as folder:
        root = Path(folder)
        data = root / "data"
        token = root / "synthetic.token"
        profile = root / "profile.json"
        env = {
            k: v for k, v in os.environ.items() if not k.startswith("CHIRON_") and k != "PYTHONPATH"
        }
        env.update(PYTHONDONTWRITEBYTECODE="1", PIP_NO_INDEX="1")
        initialized = run_installed(
            python,
            [
                "-c",
                "import json,sys; from pathlib import Path; from chiron.sample import initialize; print(json.dumps(initialize(Path(sys.argv[1]))))",
                str(data),
            ],
            env,
            root,
        )
        assert initialized["created"] and initialized["stored_unique_opportunities"] == 218
        cli = ["-m", "chiron", "--data-dir", str(data)]
        created = run_installed(
            python, [*cli, "account-new", "--token-file", str(token)], env, root
        )
        assert token.is_file() and "token" not in created
        profile.write_text(
            json.dumps(
                {
                    "major": "합성 검증 전공",
                    "year": 2,
                    "interests": ["장학"],
                    "preferred_categories": ["general"],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        saved = run_installed(
            python,
            [*cli, "put-profile", str(profile)],
            {**env, "CHIRON_TOKEN_FILE": str(token)},
            root,
        )
        assert saved["version"] == 1
        server = StdioServerParameters(
            command=str(python),
            args=[*["-I", *cli], "mcp", "--collection", "--personal"],
            cwd=root,
            env={
                "CHIRON_TOKEN_FILE": str(token),
                "PYTHONUTF8": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        for _ in range(5):
            with anyio.fail_after(60), open(os.devnull, "w") as errors:
                async with (
                    stdio_client(server, errlog=errors) as (reader, writer),
                    ClientSession(reader, writer) as session,
                ):
                    init = await session.initialize()
                    warm = await session.call_tool("get_profile", {})
                    assert not warm.isError and warm.structuredContent["profile"]["version"] == 1
                    for _call in range(5):
                        start = perf_counter()
                        answer = await session.call_tool("recommend_opportunities", {"limit": 3})
                        elapsed.append((perf_counter() - start) * 1000)
                        result = answer.structuredContent
                        assert (
                            not answer.isError
                            and result["opportunities_considered"] == 218
                            and len(result["items"]) == 3
                        )
    samples = sorted(elapsed)
    return {
        "observed_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "os": platform.platform(),
        "python": platform.python_version(),
        "server_version": init.serverInfo.version,
        "protocol": init.protocolVersion,
        "transport": "real installed stdio",
        "synthetic_accounts": 1,
        "stored_opportunities": 218,
        "requested_items": 3,
        "server_processes": 5,
        "calls_per_process": 5,
        "warmup_per_process": "one get_profile after initialize",
        "samples": len(elapsed),
        "median_ms": round(statistics.median(samples), 3),
        "p95_nearest_rank_ms": round(samples[math.ceil(0.95 * len(samples)) - 1], 3),
        "all_calls_validated": True,
        "paid_api_calls": 0,
        "model_turns": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-python", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = (
        json.dumps(
            asyncio.run(measure(args.server_python.absolute())), indent=2, ensure_ascii=False
        )
        + "\n"
    )
    if args.output:
        args.output.write_text(report, encoding="utf-8")
    print(report, end="")


if __name__ == "__main__":
    main()
