"""Relay one native client's newline-framed stdio stream to the actual public MCP process."""

import json
import os
import subprocess
import sys
import threading
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = {"search_opportunities", "get_opportunity", "get_opportunity_evidence"}


def result_record(tool, args, reply, known):
    """Keep only checked public IDs. Never persist raw tool inputs, replies or tokens."""
    result = reply.get("result")
    if not isinstance(result, dict) or "error" in reply or result.get("isError"):
        return None
    if tool == "tools/list":
        names = [t["name"] for t in result.get("tools", []) if isinstance(t.get("name"), str)]
        return {"method": "tools/list", "tools": sorted(names)}
    payload = result.get("structuredContent")
    if not isinstance(payload, dict):
        return None
    if tool == "search_opportunities" and args.get("keyword") == "장학":
        ids = [
            item["id"]
            for item in payload.get("items", [])
            if isinstance(item, dict)
            and item.get("id") in known
            and "장학" in item.get("title", "")
            and item.get("canonical_url") in known[item["id"]]
        ]
        return {"tool": tool, "ids": ids} if ids else None
    key = args.get("opportunity_id")
    if key not in known or payload.get("id") != key:
        return None
    if tool == "get_opportunity" and payload.get("canonical_url") in known[key]:
        return {"tool": tool, "ids": [key]}
    if tool == "get_opportunity_evidence":
        title = payload.get("evidence", {}).get("title", {})
        if title.get("url") in known[key]:
            return {"tool": tool, "ids": [key]}
    return None


def environment(home):
    keep = {
        "PATH",
        "PATHEXT",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "SYSTEMDRIVE",
        "TMP",
        "TEMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
    }
    return {key: value for key, value in os.environ.items() if key.upper() in keep} | {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "PYTHONUTF8": "1",
        "APPDATA": str(home / "roaming"),
        "LOCALAPPDATA": str(home / "local"),
        "XDG_CONFIG_HOME": str(home / "config"),
        "XDG_DATA_HOME": str(home / "data"),
    }


def main(data, trace):
    known = {
        key: {canonical, official}
        for key, canonical, official in json.loads(
            (ROOT / "benchmarks/compatibility/public_identity_218.json").read_bytes()
        )
    }
    session = uuid.uuid4().hex
    child = subprocess.Popen(
        [
            sys.executable,
            "-I",
            str(ROOT / "run_chiron.py"),
            "--data-dir",
            str(data),
            "mcp",
            "--collection",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=environment(data.parent / "profile"),
        cwd=data.parent,
    )
    pending = {}
    lock = threading.Lock()

    def forward_requests():
        try:
            for line in sys.stdin.buffer:
                obj = json.loads(line)
                method, params = obj.get("method"), obj.get("params", {})
                name = params.get("name") if method == "tools/call" else method
                if (name == "tools/list" or name in TOOLS) and "id" in obj:
                    with lock:
                        pending[obj["id"]] = name, params.get("arguments", {})
                child.stdin.write(line)
                child.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            pass
        finally:
            child.stdin.close()

    thread = threading.Thread(target=forward_requests, daemon=True)
    thread.start()
    try:
        with trace.open("a", encoding="utf-8", newline="\n") as report:
            for line in child.stdout:
                obj = json.loads(line)
                if "id" in obj and "method" not in obj:
                    with lock:
                        call = pending.pop(obj["id"], None)
                    if call:
                        row = result_record(*call, obj, known)
                        if row:
                            report.write(json.dumps({"session": session, **row}) + "\n")
                            report.flush()
                sys.stdout.buffer.write(line)
                sys.stdout.buffer.flush()
    except BrokenPipeError:
        pass
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(5)
            except subprocess.TimeoutExpired:
                child.kill()
        child.wait()
        child.stdout.close()
    return child.returncode


if __name__ == "__main__":
    raise SystemExit(main(*(Path(arg) for arg in sys.argv[1:])))
