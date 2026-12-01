"""Read-only public MCP relay for the matched official-excerpt study (a fresh store per call)."""

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from user_tasks_rc4 import ROOT


async def relay(args):
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("user_tasks_rc4.py")), "serve-official"],
        cwd=str(ROOT),
    )
    public = {"search_opportunities", "get_opportunity", "get_opportunity_evidence"}
    if args.action == "call" and args.tool not in public:
        raise ValueError("This study exposes public search, details and evidence only.")
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        hello = await client.initialize()
        if args.action == "catalog":
            value = [
                {"name": t.name, "description": t.description, "schema": t.inputSchema}
                for t in (await client.list_tools()).tools
                if t.name in public
            ]
            failed = False
        else:
            reply = await client.call_tool(args.tool, args.arguments)
            failed = reply.isError
            value = reply.structuredContent or [b.model_dump(mode="json") for b in reply.content]
    output = json.dumps(value, ensure_ascii=False, sort_keys=True)
    receipt = {
        "action": args.action,
        "tool": getattr(args, "tool", None),
        "arguments": getattr(args, "arguments", None),
        "protocol": hello.protocolVersion,
        "is_error": failed,
        "result_sha256": hashlib.sha256(output.encode()).hexdigest(),
    }
    with args.receipt.open("a", encoding="utf-8") as log:
        log.write(json.dumps(receipt, ensure_ascii=False) + "\n")
    print(output)
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", required=True, type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("catalog")
    call = actions.add_parser("call")
    call.add_argument("tool")
    call.add_argument("arguments", type=json.loads)
    sys.exit(asyncio.run(relay(parser.parse_args())))
