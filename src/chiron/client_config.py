"""Manage CHIRON's public stdio server in local MCP client configurations."""

import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import tomllib
from contextlib import contextmanager
from pathlib import Path

from .client_permissions import copy_access, replace_config
from .platform_runtime import data_directory

NAME = "chiron-mcp"
CLIENTS = {
    "codex": ("project", "user"),
    "claude": ("project", "local", "user"),
    "gemini": ("project", "user"),
    "antigravity": ("project", "user"),
}
ACTIONS = ("probe", "plan", "register", "repair", "unregister", "restore")
MAX_CONFIG = 32 * 1024 * 1024
BEGIN = "# BEGIN CHIRON managed public MCP server\n"
END = "# END CHIRON managed public MCP server\n"


class ClientConfigError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _path(value):
    path = Path(value).expanduser()
    if not path.is_absolute() or any(ord(ch) < 32 for ch in str(path)):
        raise ClientConfigError("INVALID_PATH", "Use an absolute path without control characters")
    return path


def _location(client, scope, project, home, use_environment):
    if client not in CLIENTS or scope not in CLIENTS[client]:
        raise ClientConfigError("INVALID_SCOPE", "This client does not support that scope")
    if client == "codex":
        root = project / ".codex" if scope == "project" else home / ".codex"
        if scope == "user" and use_environment and os.environ.get("CODEX_HOME"):
            root = _path(os.environ["CODEX_HOME"])
        return root / "config.toml", ("mcp_servers", NAME)
    if client == "gemini":
        root = project if scope == "project" else home
        if scope == "user" and use_environment and os.environ.get("GEMINI_CLI_HOME"):
            root = _path(os.environ["GEMINI_CLI_HOME"])
        return root / ".gemini" / "settings.json", (
            "mcpServers",
            NAME,
        )
    if client == "antigravity":
        root = project / ".agents" if scope == "project" else home / ".gemini" / "config"
        return root / "mcp_config.json", ("mcpServers", NAME)
    if scope == "project":
        return project / ".mcp.json", ("mcpServers", NAME)
    if use_environment and os.environ.get("CLAUDE_CONFIG_DIR"):
        raise ClientConfigError(
            "CUSTOM_CONFIG_HOME",
            "Supply --home for the intended isolated profile or use Claude's native scoped command",
        )
    keys = (
        ("projects", str(project), "mcpServers", NAME) if scope == "local" else ("mcpServers", NAME)
    )
    return home / ".claude.json", keys


def _read(path):
    if path.is_symlink() or path.parent.is_symlink():
        raise ClientConfigError(
            "UNSAFE_CONFIG", "Resolve the client configuration symlink before editing"
        )
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise ClientConfigError("UNSAFE_CONFIG", "The configuration must be a regular file")
        with path.open("rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise ClientConfigError("UNSAFE_CONFIG", "The configuration must be a regular file")
            value = stream.read(MAX_CONFIG + 1)
    except FileNotFoundError:
        return None
    if len(value) > MAX_CONFIG:
        raise ClientConfigError("CONFIG_TOO_LARGE", "The configuration exceeds the supported size")
    return value


def _digest(value):
    return None if value is None else hashlib.sha256(value).hexdigest()


def _unique(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ClientConfigError(
                "INVALID_CONFIG", "The JSON configuration contains duplicate keys"
            )
        obj[key] = value
    return obj


def _parse(data, client):
    try:
        text = (data if data is not None else (b"" if client == "codex" else b"{}\n")).decode(
            "utf-8"
        )
        obj = (
            tomllib.loads(text)
            if client == "codex"
            else json.loads(text, object_pairs_hook=_unique)
        )
        if not isinstance(obj, dict):
            raise ClientConfigError("INVALID_CONFIG", "The configuration root must be an object")
        return text, obj
    except (UnicodeError, json.JSONDecodeError, tomllib.TOMLDecodeError, RecursionError) as error:
        raise ClientConfigError(
            "INVALID_CONFIG", "The UTF-8 JSON or TOML configuration could not be parsed"
        ) from error


def _get(obj, keys):
    for key in keys:
        if not isinstance(obj, dict):
            raise ClientConfigError(
                "CONFIG_CONFLICT", "An ancestor of the server entry is not an object"
            )
        if key not in obj:
            return None
        obj = obj[key]
    if not isinstance(obj, dict):
        raise ClientConfigError("CONFIG_CONFLICT", "The server entry is not an object")
    return obj


def _skip(text, i):
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    return i


def _members(text, offset):
    """Return byte-preserving edit spans for one already-validated JSON object."""
    decoder = json.JSONDecoder()
    pos = _skip(text, offset + 1)
    previous_comma = None
    fields = {}
    while text[pos] != "}":
        start = pos
        key, pos = decoder.raw_decode(text, pos)
        value_pos = _skip(text, _skip(text, pos) + 1)
        _, end = decoder.raw_decode(text, value_pos)
        pos = _skip(text, end)
        comma = pos if text[pos] == "," else None
        fields[key] = (start, value_pos, end, previous_comma, comma)
        if comma is None:
            break
        previous_comma = comma
        pos = _skip(text, comma + 1)
    return fields


def _json_edit(text, keys, value, removal_root=None):
    pos = _skip(text, 0)
    chain = []
    for depth, key in enumerate(keys):
        fields = _members(text, pos)
        if key not in fields:
            if value is None:
                raise ClientConfigError("CONFIG_CONFLICT", "The registered entry is missing")
            branch = value
            for child in reversed(keys[depth + 1 :]):
                branch = {child: branch}
            pair = (
                json.dumps(key, ensure_ascii=False) + ": " + json.dumps(branch, ensure_ascii=False)
            )
            if fields:
                pair += ","
            return text[: pos + 1] + pair + text[pos + 1 :], depth
        span = fields[key]
        chain.append((len(fields), span))
        pos = span[1]
    depth = len(keys) - 1
    while depth > removal_root and chain[depth][0] == 1:
        depth -= 1
    start, _, end, before, after = chain[depth][1]
    if after is not None:
        end = after + 1
    elif before is not None:
        start = before
    return text[:start] + text[end:], depth


def _block(spec):
    return (
        BEGIN
        + f'[mcp_servers."{NAME}"]\n'
        + "command = "
        + json.dumps(spec["command"], ensure_ascii=False)
        + "\nargs = "
        + json.dumps(spec["args"], ensure_ascii=False)
        + "\n"
        + END
    )


def _edit(data, client, keys, old_owner, spec):
    text, obj = _parse(data, client)
    actual = _get(obj, keys)
    if actual != (old_owner["entry"] if old_owner else None):
        raise ClientConfigError(
            "CONFIG_CONFLICT", "The target entry is owned elsewhere or has changed"
        )
    if old_owner is not None and spec is not None:
        # Replace a tracked entry as one journalled file write, including a reversible upgrade.
        without, _ = _edit(data, client, keys, old_owner, None)
        return _edit(without, client, keys, None, spec)
    if spec is not None:
        owner = {"entry": spec, "new_file": data is None}
        if client == "codex":
            owner["prefix"] = "\n" if text and not text.endswith("\n") else ""
            if BEGIN in text or END in text:
                raise ClientConfigError(
                    "CONFIG_CONFLICT", "Existing CHIRON edit markers require review"
                )
            revised = text + owner["prefix"] + _block(spec)
        else:
            revised, owner["root"] = _json_edit(text, keys, spec)
        result = revised.encode("utf-8")
        if _get(_parse(result, client)[1], keys) != spec:
            raise ClientConfigError(
                "CONFIG_CONFLICT", "Could not insert the server into this configuration"
            )
        owner["installed_hash"] = _digest(result)
        return result, owner
    if old_owner["new_file"] and _digest(data) == old_owner["installed_hash"]:
        initial = (
            _block(old_owner["entry"])
            if client == "codex"
            else _json_edit("{}\n", keys, old_owner["entry"])[0]
        )
        if text == initial:
            return None, None
    if client == "codex":
        block = _block(old_owner["entry"])
        if text.count(block) != 1:
            raise ClientConfigError("CONFIG_CONFLICT", "The tracked TOML section has been edited")
        if _digest(data) == old_owner["installed_hash"]:
            block = old_owner["prefix"] + block
        revised = text.replace(block, "", 1)
    else:
        revised, _ = _json_edit(text, keys, None, old_owner["root"])
    result = revised.encode("utf-8")
    if _get(_parse(result, client)[1], keys) is not None:
        raise ClientConfigError("CONFIG_CONFLICT", "Could not remove only the tracked server")
    return result, None


def _atomic(path, payload, expected):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    current = _read(path)
    if current != expected:
        raise ClientConfigError(
            "CONFIG_CHANGED",
            "The file changed during this operation. Retry after reviewing the configuration",
        )
    if payload is None:
        if current is not None:
            path.unlink()
        return
    snapshot = path.stat() if current is not None else None
    fd, temp = tempfile.mkstemp(prefix=".chiron-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            if current is not None:
                try:
                    copy_access(path, Path(temp), stream.fileno())
                except OSError as error:
                    raise ClientConfigError(
                        "ACCESS_METADATA", "The original access controls could not be copied safely"
                    ) from error
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        if _read(path) != expected:
            raise ClientConfigError("CONFIG_CHANGED", "The file changed during this operation")
        if snapshot is not None:
            after = path.stat()
            if not os.path.samestat(snapshot, after) or snapshot.st_ctime_ns != after.st_ctime_ns:
                raise ClientConfigError(
                    "CONFIG_CHANGED",
                    "File access controls or identity changed during this operation",
                )
        try:
            replace_config(Path(temp), path, existing=current is not None)
        except FileExistsError as error:
            raise ClientConfigError(
                "CONFIG_CHANGED", "Another writer created the configuration first"
            ) from error
    finally:
        Path(temp).unlink(missing_ok=True)


@contextmanager
def _lock(directory, key):
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    lock = directory / (key + ".lock")
    if directory.is_symlink() or lock.is_symlink():
        raise ClientConfigError("UNSAFE_CONFIG", "The receipt directory or lock is a symlink")
    with lock.open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt

                if stream.tell() == 0:
                    stream.write(b"0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ClientConfigError(
                "CLIENT_BUSY", "Another CHIRON client edit is active. Retry shortly"
            ) from error
        yield


def _check_receipt_state(record, client, depth):
    if not isinstance(record, dict) or set(record) != {"owned", "undo"}:
        raise ValueError
    owner = record["owned"]
    undo = record["undo"]
    if owner is not None:
        if type(owner["new_file"]) is not bool or len(bytes.fromhex(owner["installed_hash"])) != 32:
            raise ValueError
        if client == "codex":
            if owner["prefix"] not in ("", "\n"):
                raise ValueError
        elif type(owner["root"]) is not int or not 0 <= owner["root"] < depth:
            raise ValueError
    for tracked in (owner, undo):
        if tracked is None:
            continue
        entry = tracked["entry"]
        if entry is None and tracked is undo:
            continue
        allowed = {"command", "args", "type"} if client == "claude" else {"command", "args"}
        if set(entry) != allowed or entry.get("type", "stdio") != "stdio":
            raise ValueError
        args = entry["args"]
        # Receipts from the first candidate used the same public command without -I.
        if isinstance(args, list) and args[:1] == ["-I"]:
            args = args[1:]
        if (
            not isinstance(args, list)
            or len(args) != 6
            or args[:3] != ["-m", "chiron", "--data-dir"]
            or args[4:] != ["mcp", "--collection"]
        ):
            raise ValueError
        _path(entry["command"])
        _path(args[3])


def _receipt(path, client, depth):
    value = _read(path)
    if value is None:
        return {"owned": None, "undo": None}
    try:
        receipt = json.loads(value, object_pairs_hook=_unique)
        _check_receipt_state({k: v for k, v in receipt.items() if k != "pending"}, client, depth)
        if "pending" in receipt:
            pending = receipt["pending"]
            for field in ("before_hash", "after_hash"):
                checksum = pending[field]
                if checksum is not None and len(bytes.fromhex(checksum)) != 32:
                    raise ValueError
            _check_receipt_state(pending["commit"], client, depth)
        return receipt
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as error:
        raise ClientConfigError(
            "INVALID_RECEIPT", "The local CHIRON client backup is unreadable"
        ) from error


def _save(path, obj):
    _atomic(path, json.dumps(obj, ensure_ascii=False, indent=2).encode() + b"\n", _read(path))


def _native(client, scope, spec):
    if client == "antigravity":
        # Antigravity documents JSON registration and the interactive /mcp manager.
        return None, None
    if client == "codex":
        if scope == "project":
            return None, None
        return [client, "mcp", "add", NAME, "--", spec["command"], *spec["args"]], [
            client,
            "mcp",
            "remove",
            NAME,
        ]
    if client == "claude":
        return [
            client,
            "mcp",
            "add-json",
            "--scope",
            scope,
            NAME,
            json.dumps(spec, ensure_ascii=False),
        ], [client, "mcp", "remove", "--scope", scope, NAME]
    return [
        client,
        "mcp",
        "add",
        "--scope",
        scope,
        "--transport",
        "stdio",
        NAME,
        spec["command"],
        "--",
        *spec["args"],
    ], [client, "mcp", "remove", "--scope", scope, NAME]


def _overlaps(client, scope, project, profile, use_environment):
    entries = {}
    unreadable = []
    for other in CLIENTS[client]:
        if other == scope:
            continue
        try:
            path, keys = _location(client, other, project, profile, use_environment)
            found = _get(_parse(_read(path), client)[1], keys)
        except (ClientConfigError, OSError):
            unreadable.append(other)
        else:
            if found is not None:
                entries[other] = found
    return entries, unreadable


def _check_overlap(entries, spec):
    if any(value != spec for value in entries.values()):
        raise ClientConfigError(
            "SCOPE_CONFLICT",
            "Another client scope registers a different CHIRON server for this project",
        )


def _previous_launcher(spec):
    return {**spec, "args": spec["args"][1:]}


def _apply(action, receipt_path, path, client, keys, desired, result, overlaps):
    data = _read(path)
    receipt = _receipt(receipt_path, client, len(keys))
    if "pending" in receipt:
        pending = receipt.pop("pending")
        if pending["after_hash"] == _digest(data):
            receipt = pending["commit"]
        elif pending["before_hash"] != _digest(data):
            raise ClientConfigError(
                "RECOVERY_CONFLICT",
                "The configuration changed during recovery. Review the local receipt",
            )
        _save(receipt_path, receipt)
    owner = receipt["owned"]
    spec = desired(owner)
    existing = _get(_parse(data, client)[1], keys)
    # Only an explicit repair can recreate a missing entry from our receipt.
    # A changed or foreign value belongs to the user and must survive repair.
    if owner and existing is None:
        if action == "repair":
            owner = None
        elif action == "unregister":
            _save(receipt_path, {"owned": None, "undo": None})
            return {**result, "status": "already_absent", "changed": False}
    if owner and owner["entry"] != existing:
        raise ClientConfigError(
            "CONFIG_CONFLICT", "The tracked CHIRON entry changed. Review it before continuing"
        )
    if action in {"register", "repair"}:
        _check_overlap(overlaps, spec)
        if existing == spec:
            return {
                **result,
                "status": "already_registered" if owner else "present_unmanaged",
                "changed": False,
            }
        if existing is not None and not (owner and existing == _previous_launcher(spec)):
            raise ClientConfigError(
                "CONFIG_CONFLICT", "A different server is registered under the CHIRON name"
            )
        if not Path(spec["command"]).is_file() or not os.access(spec["command"], os.X_OK):
            raise ClientConfigError(
                "PYTHON_UNAVAILABLE", "The installed Python executable was not found"
            )
        target, status = spec, "registered"
    elif action == "unregister":
        if existing is None:
            return {**result, "status": "already_absent", "changed": False}
        if not owner:
            raise ClientConfigError(
                "UNMANAGED_ENTRY", "This CHIRON installation did not create the server entry"
            )
        target, status = None, "unregistered"
    else:
        if receipt["undo"] is None:
            return {**result, "status": "nothing_to_restore", "changed": False}
        target, status = receipt["undo"]["entry"], "restored"
        if target is not None:
            _check_overlap(overlaps, target)
    updated, new_owner = _edit(data, client, keys, owner, target)
    commit = {
        "owned": new_owner,
        "undo": None if action == "restore" else {"entry": owner["entry"] if owner else None},
    }
    pending = {"before_hash": _digest(data), "after_hash": _digest(updated), "commit": commit}
    _save(receipt_path, {**receipt, "pending": pending})
    try:
        _atomic(path, updated, data)
    except ClientConfigError as error:
        if error.code in ("CONFIG_CHANGED", "ACCESS_METADATA"):
            _save(receipt_path, receipt)
        raise
    _save(receipt_path, commit)
    return {**result, "status": status, "changed": True}


def manage_client(
    action,
    client,
    *,
    scope="project",
    project_dir=None,
    home=None,
    python=None,
    data_dir=None,
    state_dir=None,
):
    """Plan, inspect, or reversibly register a public-only stdio server in one scope."""
    if action not in ACTIONS:
        raise ClientConfigError("INVALID_ACTION", "Unknown client lifecycle operation")
    project = _path(project_dir or Path.cwd()).resolve()
    profile = _path(home or Path.home()).resolve()
    path, keys = _location(client, scope, project, profile, home is None)
    state = _path(state_dir) if state_dir else profile / ".chiron" / "client-state"
    key = hashlib.sha256(os.fsencode(f"{client}\0{profile}")).hexdigest()
    receipt = state / (hashlib.sha256(json.dumps([str(path), keys]).encode()).hexdigest() + ".json")

    def desired(owner):
        previous = owner["entry"] if owner else None
        executable = _path(python or (previous["command"] if previous else sys.executable))
        if data_dir is not None:
            directory = _path(data_dir)
        elif previous:
            directory = _path(previous["args"][-3])
        else:
            directory = _path(data_directory(home=profile if home is not None else None))
        spec = {
            "command": str(executable),
            "args": ["-I", "-m", "chiron", "--data-dir", str(directory), "mcp", "--collection"],
        }
        if client == "claude":
            spec["type"] = "stdio"
        return spec

    result = {
        "client": client,
        "scope": scope,
        "config_path": str(path),
        "server": NAME,
        "client_available": shutil.which("agy" if client == "antigravity" else client) is not None,
    }
    if action in ("plan", "probe"):
        overlaps, unreadable = _overlaps(client, scope, project, profile, home is None)
        existing = _get(_parse(_read(path), client)[1], keys)
        stored = _receipt(receipt, client, len(keys))
        owner = stored["owned"]
        spec = desired(owner)
        conflicts = [name for name, entry in overlaps.items() if entry != spec]
        result.update(
            other_scope_conflicts=conflicts,
            same_entry_scopes=[name for name, entry in overlaps.items() if entry == spec],
            unverified_scopes=unreadable,
        )
        upgrade_available = bool(owner and existing == owner["entry"] == _previous_launcher(spec))
        status = (
            "absent"
            if existing is None
            else "managed"
            if owner and existing == owner["entry"]
            else "present_unmanaged"
        )
        if owner and existing != owner["entry"]:
            status = "conflict"
        if stored.get("pending"):
            status = "recovery_pending"
        if action == "plan":
            add, remove = _native(client, scope, spec)
            result.update(
                entry=spec,
                native_add_argv=add,
                native_remove_argv=remove,
                collision=bool(conflicts)
                or (existing is not None and existing != spec and not upgrade_available),
                isolation_upgrade_available=upgrade_available,
            )
        return {**result, "status": status, "changed": False}
    with _lock(state, key):
        overlaps, _ = _overlaps(client, scope, project, profile, home is None)
        return _apply(action, receipt, path, client, keys, desired, result, overlaps)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("client", choices=CLIENTS)
    parser.add_argument("--scope", choices=("project", "user", "local"), default="project")
    for option in ("project-dir", "home", "python", "data-dir", "state-dir"):
        parser.add_argument("--" + option, type=Path)
    args = parser.parse_args(argv)
    try:
        result = manage_client(**vars(args))
    except (ClientConfigError, OSError) as error:
        print(
            json.dumps(
                {
                    "error": getattr(error, "code", "LOCAL_IO_ERROR"),
                    "message": str(error)
                    if isinstance(error, ClientConfigError)
                    else "Check access to the selected client and state paths",
                }
            ),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
