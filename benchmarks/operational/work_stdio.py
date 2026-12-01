"""Offer a general public CHIRON stdio tool catalog to a host with terminal access.

Each invocation seeds only temporary synthetic data. The caller chooses every tool and
argument. This measures the terminal relay separately from native plugin registration.
"""

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from chiron.scholarship_demo import seed_scholarship_demo  # noqa: E402
from chiron.service import Chiron  # noqa: E402


async def request(args, data):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    seed_scholarship_demo(Chiron(data))
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "run_chiron.py"), "--data-dir", str(data), "mcp", "--collection"],
        cwd=str(data),
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        hello = await client.initialize()
        if args.action == "catalog":
            result = [
                {"name": tool.name, "schema": tool.inputSchema, "description": tool.description}
                for tool in (await client.list_tools()).tools
            ]
            error = False
        else:
            response = await client.call_tool(args.name, args.arguments)
            result = response.structuredContent or [
                block.model_dump(mode="json") for block in response.content
            ]
            error = response.isError
        encoded = json.dumps(result, ensure_ascii=False, sort_keys=True)
        entry = {
            "protocol": hello.protocolVersion,
            "action": args.action,
            "tool": getattr(args, "name", None),
            "arguments": getattr(args, "arguments", None),
            "is_error": error,
            "result_sha256": hashlib.sha256(encoded.encode()).hexdigest(),
        }
        with args.receipt.open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")
        print(encoded)
        return int(error)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, required=True)
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("catalog")
    call = subs.add_parser("call")
    call.add_argument("name")
    call.add_argument("arguments", type=json.loads)
    with TemporaryDirectory(prefix="chiron-host-relay-") as tmp:
        sys.exit(asyncio.run(request(parser.parse_args(), Path(tmp))))
