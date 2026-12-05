"""Portable projections of an owner's local store and explicitly applied JSON edits."""

import json
import os
import stat
import sys
from pathlib import Path
from tempfile import mkdtemp

from .client_permissions import replace_config
from .core import ChironError, digest, json_text, now
from .credentials import _private_windows_acl

_SCHEMA = "chiron.local-memory/1"
_FILES = {
    "memory/PROFILE.json",
    "memory/CAREER.md",
    "memory/EXPERIENCES.md",
    "applications/TRACKER.json",
    "applications/RESUME.md",
    "applications/PERSONAL_STATEMENT.md",
    "state/STATE.json",
    "state/HANDOFF.md",
    "state/events.jsonl",
}
_LIMIT = 16_000_000


def _private_folder(path):
    path.mkdir(mode=0o700, parents=False, exist_ok=True)
    if path.is_symlink() or path.is_junction() or not path.is_dir():
        raise ChironError("LOCAL_PATH", "Export path must be a private local directory")
    if os.name == "nt":
        _private_windows_acl(path)
    else:
        info = path.stat()
        if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077:
            raise ChironError("LOCAL_PATH", "Export directory must belong to the OS user")


def _write_new(path, content):
    content = content.encode("utf-8")
    if len(content) > _LIMIT:
        raise ChironError("EXPORT_LIMIT", "A portable view is larger than the export allowance")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags, 0o600), "wb") as stream:
        if os.name == "nt":
            _private_windows_acl(path)
        stream.write(content)
        stream.flush()
        os.fsync(stream.fileno())
    return {"sha256": digest(content), "bytes": len(content)}


def _payload(profile, history):
    latest = {item["id"]: item for item in history.get("experience_versions", [])}
    states = {item["id"]: item for item in history.get("work_state_versions", [])}
    current = states.get(
        "current", {"id": "current", "version": 0, "updated_at": None, "handoff": ""}
    )
    documents = {
        doc["id"]: doc
        for doc in history.get("career_document_versions", [])
        if doc["status"] == "user_confirmed"
    }
    apps = [
        {key: app[key] for key in ("opportunity_id", "status", "updated_at", "version", "events")}
        for app in history["applications"]
    ]
    views = {
        "memory/PROFILE.json": json_text(
            {
                "schema": "chiron.profile/1",
                "base_version": profile.get("version", 0),
                "profile": {key: value for key, value in profile.items() if key != "version"},
            }
        ),
        "memory/CAREER.md": "# 커리어 요약\n\n"
        + "\n".join(
            f"- {name}: {', '.join(value) if isinstance(value, list) else value}"
            for name in ("major", "career_goals", "competencies", "certifications")
            if (value := profile.get(name))
        ),
        "memory/EXPERIENCES.md": "# 확인한 경험\n\n"
        + "\n\n".join(
            f"## {item['title']}\n\n{item['action']}"
            + (f"\n\n팀 성과: {item['team_result']}" if item.get("team_result") else "")
            for item in latest.values()
            if item["status"] == "user_confirmed"
        ),
        "applications/TRACKER.json": json_text(
            {"schema": "chiron.tracker/1", "applications": apps}
        ),
        "state/STATE.json": json_text(
            {
                "schema": "chiron.work-state/1",
                "state": {key: value for key, value in current.items() if key != "handoff"},
            }
        ),
        "state/HANDOFF.md": "# 인수인계\n\n" + current.get("handoff", ""),
        "state/events.jsonl": "\n".join(
            json_text(
                {
                    "event": "work_state_revision",
                    "id": item["id"],
                    "version": item["version"],
                    "updated_at": item["updated_at"],
                    "status": item["status"],
                }
            )
            for item in history.get("work_state_versions", [])
        ),
    }
    for kind, name in {"resume": "RESUME.md", "cover_letter": "PERSONAL_STATEMENT.md"}.items():
        docs = [doc for doc in documents.values() if doc["kind"] == kind]
        views[f"applications/{name}"] = "\n\n".join(
            "# "
            + doc["title"]
            + "\n\n"
            + "\n".join(
                dict.fromkeys(
                    fact["quote"]
                    for section in [doc["profile"], *doc["experiences"]]
                    for fact in section["evidence"].values()
                )
            )
            for doc in docs
        )
    return views


def export_local_files(memory, token) -> dict:
    """Return a new, private snapshot. A receipt appears only after all views are written."""
    history = memory.export(token)
    profile = dict(history["profile_versions"][-1]) if history["profile_versions"] else {}
    profile.pop("financial_context", None)
    root = memory.db.path.parent.resolve() / "local-exports"
    _private_folder(root)
    bundle = Path(mkdtemp(prefix="memory-", dir=root))
    _private_folder(bundle)
    for name in ("memory", "applications", "state"):
        _private_folder(bundle / name)
    files = {
        name: _write_new(bundle / name, value + "\n")
        for name, value in _payload(profile, history).items()
    }
    result = {"schema": _SCHEMA, "generated_at": now(), "files": files}
    pending = bundle / ".manifest.pending"
    _write_new(pending, json_text(result) + "\n")
    replace_config(pending, bundle / "manifest.json", existing=False)
    pending.unlink(missing_ok=True)
    return {"bundle": str(bundle), **result}


def _read_regular(path, limit):
    if path.is_symlink() or path.is_junction() or not path.is_file():
        raise ChironError("LOCAL_PATH", "Expected a regular local file")
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ChironError("LOCAL_PATH", "Expected a regular local file")
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ChironError("EXPORT_LIMIT", "File exceeds the local size allowance")
    return data


def verify_local_files(bundle: Path) -> dict:
    if bundle.is_symlink() or bundle.is_junction() or not bundle.is_dir():
        raise ChironError("LOCAL_PATH", "Expected the exported directory")
    for folder in ("memory", "applications", "state"):
        path = bundle / folder
        if path.is_symlink() or path.is_junction() or not path.is_dir():
            raise ChironError("LOCAL_PATH", "Unexpected portable directory")
    receipt = json.loads(_read_regular(bundle / "manifest.json", 20_000))
    if (
        not isinstance(receipt, dict)
        or receipt.get("schema") != _SCHEMA
        or (not isinstance(receipt.get("files"), dict) or set(receipt["files"]) != _FILES)
    ):
        raise ChironError("EXPORT_SCHEMA", "Unknown portable export format")
    invalid = []
    for name, info in receipt["files"].items():
        path = bundle / name
        if not path.exists() and not path.is_symlink():
            invalid.append(name)
            continue
        data = _read_regular(path, _LIMIT)
        if {"sha256": digest(data), "bytes": len(data)} != info:
            invalid.append(name)
    return {"schema": _SCHEMA, "ok": not invalid, "changed_files": sorted(invalid)}


def apply_profile_file(memory, token, path: Path, *, confirmed=False):
    if confirmed is not True or memory.local_access(token) != "owner":
        raise ChironError(
            "CONFIRMATION_REQUIRED", "Only the owner can apply a reviewed profile file"
        )
    data = json.loads(_read_regular(path, 32_768))
    if (
        not isinstance(data, dict)
        or data.keys() != {"schema", "base_version", "profile"}
        or (data["schema"] != "chiron.profile/1" or type(data["base_version"]) is not int)
    ):
        raise ChironError("EXPORT_SCHEMA", "Expected a versioned CHIRON profile file")
    return memory.put_profile(token, data["profile"], data["base_version"])


def apply_work_state_files(memory, token, bundle: Path, *, confirmed=False):
    if confirmed is not True or memory.local_access(token) != "owner":
        raise ChironError(
            "CONFIRMATION_REQUIRED", "Only the owner can apply reviewed handoff files"
        )
    # Validate the layout and upper bounds while allowing deliberate edits to these views.
    verify_local_files(bundle)
    data = json.loads(_read_regular(bundle / "state/STATE.json", 32_768))
    if (
        not isinstance(data, dict)
        or set(data) != {"schema", "state"}
        or (data["schema"] != "chiron.work-state/1" or not isinstance(data["state"], dict))
    ):
        raise ChironError("EXPORT_SCHEMA", "Expected CHIRON work state and its base revision")
    state = data["state"]
    if state.keys() - {"id", "version", "updated_at", "task", "status", "related_ids"} or (
        state.get("id") != "current" or not {"version", "task", "status"}.issubset(state)
    ):
        raise ChironError("EXPORT_SCHEMA", "Expected a versioned current task")
    handoff = _read_regular(bundle / "state/HANDOFF.md", 24_000).decode("utf-8")
    for heading in ("# 인수인계\n\n", "# 인수인계\r\n\r\n"):
        if handoff.startswith(heading):
            handoff = handoff[len(heading) :]
            break
    fields = {key: state[key] for key in ("task", "status", "related_ids") if key in state}
    return memory.put_work_state(
        token,
        "current",
        fields | {"handoff": handoff},
        expected_version=state["version"],
    )


def client_config(memory, client_id, token_file: Path) -> dict:
    """Produce a connection entry without editing client preferences or emitting a secret."""
    path = token_file.expanduser().absolute()
    raw = _read_regular(path, 128).decode("ascii").strip()
    if os.name != "nt" and (path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077):
        raise ChironError(
            "TOKEN_PERMISSIONS", "The credential must be readable only by the OS user"
        )
    permission = memory.client_access(raw, client_id)
    entry = {
        "command": sys.executable,
        "args": [
            "-I",
            "-m",
            "chiron",
            "--data-dir",
            str(memory.db.path.parent.resolve()),
            "mcp",
            "--collection",
            "--personal",
        ],
        "env": {"CHIRON_TOKEN_FILE": str(path)},
    }
    name = "chiron-personal"
    if client_id == "codex":
        snippet = (
            f"[mcp_servers.{name}]\n"
            f"command = {json.dumps(entry['command'], ensure_ascii=False)}\n"
            f"args = {json.dumps(entry['args'], ensure_ascii=False)}\n"
            f"[mcp_servers.{name}.env]\n"
            f"CHIRON_TOKEN_FILE = {json.dumps(str(path), ensure_ascii=False)}\n"
        )
        return {"client": client_id, "permission": permission, "server": name, "toml": snippet}
    if client_id == "claude":
        entry["type"] = "stdio"
    return {"client": client_id, "permission": permission, "config": {"mcpServers": {name: entry}}}
