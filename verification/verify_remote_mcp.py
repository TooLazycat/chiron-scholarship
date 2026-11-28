"""Exercise MCP over loopback TCP, or explicitly select an independent in-process measurement."""

import argparse
import asyncio
import errno
import json
import socket
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


async def verify_sessions(url, http):
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    from chiron.integrations.mcp_server import PUBLIC_TOOLS

    called = set()
    first_id = None
    for index in range(2):
        async with (
            streamable_http_client(url, http_client=http) as (reader, writer, get_session_id),
            ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=12)) as client,
        ):
            hello = await client.initialize()
            tools = {t.name for t in (await client.list_tools()).tools}
            if (
                hello.serverInfo.name != "chiron-mcp"
                or tools != PUBLIC_TOOLS
                or get_session_id() is not None
            ):
                raise ValueError("Unexpected public transport contract")

            async def call(name, args):
                result = await client.call_tool(name, args)
                if result.isError or not isinstance(result.structuredContent, dict):
                    raise ValueError("Public tool did not return structured data")
                called.add(name)
                return result.structuredContent

            if index == 0:
                coverage = await call("get_coverage", {})
                listings = await call("search_opportunities", {"keyword": "장학", "limit": 1})
                unicode_matches = len(listings["items"])
                if not listings["items"]:
                    listings = await call("search_opportunities", {"limit": 1})
                sources = await call("list_sources", {"limit": 1})
                if not listings["items"] or not sources["sources"]:
                    raise ValueError(
                        "The protocol probe requires public records and a registered source"
                    )
                source_id = sources["sources"][0]["id"]
                source = await call("get_source_status", {"source_id": source_id})
                if source["source"]["id"] != source_id:
                    raise ValueError("Source identity mismatch")
                first_id = listings["items"][0]["id"]
                args = {"opportunity_id": first_id}
                item = await call("get_opportunity", args)
                evidence = await call("get_opportunity_evidence", args)
                history = await call("get_opportunity_history", args)
                if any(
                    response["id"] != first_id for response in (item, evidence, history)
                ) or not isinstance(evidence["evidence"], dict):
                    raise ValueError("Public evidence identity mismatch")
                if unicode_matches and not any(
                    "장학" in version["fields"]["record"]["title"]
                    for version in history["versions"]
                ):
                    raise ValueError("Korean source title was not preserved")
                protocol = hello.protocolVersion
            elif (
                hello.protocolVersion != protocol
                or (await call("get_opportunity", {"opportunity_id": first_id}))["id"] != first_id
            ):
                raise ValueError("MCP reconnection identity mismatch")
    return {
        "protocol_version": protocol,
        "server_version": hello.serverInfo.version,
        "tools": sorted(called),
        "initialized_clients": 2,
        "stateless": True,
        "same_notice_after_reconnect": True,
        "unicode_matches_in_first_page": unicode_matches,
        "stored_unique_opportunities": coverage["stored_unique_opportunities"],
    }


async def run_asgi(data):
    import httpx

    from chiron.integrations.remote_mcp import create_app

    app = create_app(data)
    base = "http://127.0.0.1:8787"
    async with (
        asyncio.timeout(45),
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            base_url=base, transport=httpx.ASGITransport(app=app), trust_env=False
        ) as http,
    ):
        for path in ("/healthz", "/readyz"):
            (await http.get(path)).raise_for_status()
        result = await verify_sessions(base + "/mcp", http)
    if app.state.running:
        raise ValueError("Server did not finish its lifespan")
    return {"status": "PASSED", "scope": "asgi_in_process", "graceful_shutdown": True, **result}


async def run(data):
    import httpx
    import uvicorn

    from chiron.integrations.remote_mcp import create_app
    from chiron.integrations.remote_settings import RemoteSettings

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", 0))
            sock.listen(16)
        except OSError as exc:
            if exc.errno in {errno.EPERM, errno.EACCES, errno.EAFNOSUPPORT}:
                return {
                    "status": "BLOCKED",
                    "scope": "tcp_loopback",
                    "stage": "bind",
                    "errno": exc.errno,
                }
            raise
        port = sock.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        app = create_app(data, RemoteSettings(port=port))
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                ws="none",
                proxy_headers=False,
                access_log=False,
                log_level="warning",
                timeout_graceful_shutdown=3,
            )
        )
        task = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            async with asyncio.timeout(45):
                while not server.started:
                    if task.done():
                        await task
                        raise ValueError("Server stopped before becoming ready")
                    await asyncio.sleep(0.02)
                async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=12) as http:
                    for path in ("/healthz", "/readyz"):
                        (await http.get(path)).raise_for_status()
                    result = await verify_sessions(base + "/mcp", http)
        finally:
            server.should_exit = True
            await asyncio.wait_for(task, 8)
        if app.state.running:
            raise ValueError("Server did not finish its lifespan")
        return {"status": "PASSED", "scope": "tcp_loopback", "graceful_shutdown": True, **result}


def main(argv=None):
    sys.path.insert(0, str(ROOT / "src"))
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument(
        "--data-dir",
        type=Path,
        help="Existing public database; by default use a temporary public snapshot",
    )
    options.add_argument("--output", type=Path)
    options.add_argument("--transport", choices=("tcp", "asgi"), default="tcp")
    args = options.parse_args(argv)
    probe = run if args.transport == "tcp" else run_asgi
    try:
        if args.data_dir:
            report = asyncio.run(probe(args.data_dir.resolve()))
        else:
            from chiron.sample import initialize

            with tempfile.TemporaryDirectory(prefix="chiron-http-probe-") as tmp:
                root = Path(tmp)
                initialize(root)
                report = asyncio.run(probe(root))
                if (root / "private.sqlite3").exists():
                    raise ValueError("Public probe created private data")
    except (Exception, SystemExit) as exc:
        report = {
            "status": "FAILED",
            "scope": "tcp_loopback" if args.transport == "tcp" else "asgi_in_process",
            "reason": type(exc).__name__,
        }
    report["checked_at"] = datetime.now(UTC).isoformat()
    output = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)
    return {"PASSED": 0, "BLOCKED": 2, "FAILED": 1}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
