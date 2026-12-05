"""Run a delegated synthetic stdio client with an isolated account; never print credentials."""

import argparse
import asyncio
import hashlib
import json
import sqlite3
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def setup(root, state, replay_body=None):
    sys.path.insert(0, str(root / "src"))
    from chiron.application_copilot import ApplicationCopilot
    from chiron.copilot_access import set_client_access
    from chiron.local_memory import _write_new
    from chiron.service import Chiron

    state.mkdir(mode=0o700)
    if replay_body is not None:
        data = replay_body.read_bytes()
        if digest(data) != json.loads((HERE / "protocol.json").read_text())["snapshot_sha256"]:
            raise ValueError("The replay file does not match the preregistered input")
        (state / "replay.html").write_bytes(data)
    service = Chiron(state / "data")
    owner = service.memory.create_account(only_if_empty=True)["token"]
    app = ApplicationCopilot(service, owner)
    source = HERE / "portfolio.md"
    app.portfolio.import_file(owner, source, kind="portfolio")
    for fact in app.portfolio.inventory(owner)["facts"]:
        app.portfolio.review_fact(
            owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
        )
    service.memory.grant_client(owner, "codex", "read_write", state / "client.token")
    set_client_access(service.memory, owner, "codex", "prepare")
    # Owner credentials stay local to support the separate consented writing turn.
    _write_new(state / "owner.token", owner)
    inventory = app.portfolio.inventory(owner)
    with sqlite3.connect(
        (state / "data" / "private.sqlite3").as_uri() + "?mode=ro", uri=True
    ) as db:
        initial = db.execute("SELECT count(*) FROM copilot_applications").fetchone()[0]
    dump(
        state / "start.json",
        {
            "portfolio_sha256": digest(source.read_bytes()),
            "confirmed_facts": sum(f["usable"] for f in inventory["facts"]),
            "experiences": len(inventory["experiences"]),
            "initial_applications": initial,
        },
    )


def grant_writing(root, state):
    sys.path.insert(0, str(root / "src"))
    from chiron.copilot_access import set_client_access
    from chiron.service import Chiron

    service = Chiron(state / "data")
    set_client_access(service.memory, (state / "owner.token").read_text(), "codex", "writing")


def serve_replay(root, state):
    # Offline control only. The live arm always runs the unmodified executable.
    sys.path.insert(0, str(root / "src"))
    from chiron import job_intake
    from chiron.cli import main as cli
    from chiron.collectors.network import Page

    protocol = json.loads((HERE / "protocol.json").read_text())
    body = (state / "replay.html").read_bytes()
    if digest(body) != protocol["snapshot_sha256"]:
        raise ValueError("Invalid offline input")

    class RecordedPage:
        def __init__(self, *args, **kwargs):
            pass

        def get(self, url):
            if url != protocol["official_url"]:
                raise ValueError("No offline recording for this URL")
            return Page(url, body.decode("utf-8"))

    job_intake.PublicHTTPS = RecordedPage
    sys.argv = ["chiron", "--data-dir", str(state / "data"), "mcp", "--personal"]
    raise SystemExit(cli())


async def invoke(root, state, action, tool):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = [str(root / "run_chiron.py"), "--data-dir", str(state / "data"), "mcp", "--personal"]
    if (state / "replay.html").exists():
        server = [
            str(Path(__file__).resolve()),
            "--root",
            str(root),
            "--state",
            str(state),
            "serve",
        ]
    parameters = StdioServerParameters(
        command=sys.executable,
        cwd=str(root),
        args=server,
        env={"CHIRON_TOKEN_FILE": str(state / "client.token")},
    )
    async with stdio_client(parameters) as pipes, ClientSession(*pipes) as session:
        await session.initialize()
        start = time.perf_counter()
        if action == "list":
            arguments = {}
            result = [
                {"name": t.name, "description": t.description, "inputSchema": t.inputSchema}
                for t in (await session.list_tools()).tools
            ]
        else:
            arguments = json.load(sys.stdin)
            response = await session.call_tool(tool, arguments)
            result = {
                "isError": response.isError,
                "result": response.structuredContent
                if response.structuredContent is not None
                else [item.model_dump(mode="json") for item in response.content],
            }
        elapsed = time.perf_counter() - start
    event = {
        "action": action,
        "tool": tool,
        "arguments": arguments,
        "result": result,
        "seconds": elapsed,
    }
    with (state / "transport.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(event, ensure_ascii=False) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Frozen product checkout")
    parser.add_argument("--state", type=Path, required=True, help="Fresh scratch directory")
    parser.add_argument("--replay-body", type=Path, help="One frozen public page for offline setup")
    parser.add_argument("action", choices=["setup", "grant-writing", "list", "call", "serve"])
    parser.add_argument("tool", nargs="?")
    args = parser.parse_args()
    root = args.root.resolve()
    state = args.state.resolve()
    if args.action == "setup":
        setup(root, state, args.replay_body)
    elif args.action == "serve":
        serve_replay(root, state)
    elif args.action == "grant-writing":
        grant_writing(root, state)
    elif (args.action == "list" and not args.tool) or (args.action == "call" and args.tool):
        asyncio.run(invoke(root, state, args.action, args.tool))
    else:
        parser.error("Use list or call TOOL")


if __name__ == "__main__":
    main()
