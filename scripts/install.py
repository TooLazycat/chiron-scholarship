"""Install and maintain a local CHIRON runtime without changing system Python."""

import argparse
import json
import os
import platform
import re
import shutil
import sqlite3
import subprocess
import sys
import sysconfig
import tempfile
import time
import uuid
import venv
import zipfile
from contextlib import closing, contextmanager
from pathlib import Path

if __package__:
    from .install_source import (
        checked_lock,
        embedded_kit,
        file_hash,
        local_environment,
        packaging_class,
        pip_command,
        safe_name,
        select_wheel,
    )
else:
    from install_source import (
        checked_lock,
        embedded_kit,
        file_hash,
        local_environment,
        packaging_class,
        pip_command,
        safe_name,
        select_wheel,
    )

ROOT = Path(__file__).resolve().parents[1]
OWNER = "org.project-chiron.installer/1"
CLIENT_BINARIES = {"codex": "codex", "claude": "claude", "gemini": "gemini", "antigravity": "agy"}
CLIENT_HOME_VARS = ("CODEX_HOME", "CLAUDE_CONFIG_DIR", "GEMINI_CLI_HOME", "HOME", "USERPROFILE")
GEN = re.compile(r"[a-f0-9]{32}\Z")
ROUTER_CODE = """import json, os, re, site, sys
from pathlib import Path
root = Path(PREFIX)
state = json.loads((root / "current.json").read_text(encoding="utf-8"))
revision = state["generation"]
if not re.fullmatch("[0-9a-f]{32}", revision):
    raise RuntimeError("Invalid CHIRON installation manifest")
env = root / "generations" / revision / "env"
site_dir = env / ("Lib/site-packages" if os.name == "nt" else
                  "lib/python%d.%d/site-packages" % sys.version_info[:2])
if not site_dir.is_dir():
    raise RuntimeError("The selected CHIRON environment is missing")
sys.prefix = sys.exec_prefix = str(env)
site.addsitedir(str(site_dir))
"""


def default_locations():
    home = Path.home()
    if os.name == "nt":
        configured = Path(os.environ.get("LOCALAPPDATA", ""))
        parent = configured if configured.is_absolute() else home / "AppData/Local"
    elif sys.platform == "darwin":
        parent = home / "Library/Application Support"
    else:
        configured = Path(os.environ.get("XDG_DATA_HOME", ""))
        parent = configured if configured.is_absolute() else home / ".local/share"
        return parent / "chiron-runtime", parent / "chiron"
    return parent / "CHIRON-runtime", parent / "CHIRON"


def executable(env):
    return env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _read(path):
    if path.is_symlink():
        raise ValueError("Refusing an installer state symlink")
    if not path.exists():
        return None
    if path.stat().st_size > 32 * 1024 * 1024:
        raise ValueError("Installer state exceeds its size limit")
    return json.loads(path.read_text(encoding="utf-8"))


def _save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
        tmp = Path(f.name)
    try:
        os.replace(tmp, path)
        if os.name != "nt":
            directory = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def _lock(prefix):
    prefix.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
    lock = prefix.parent / ("." + prefix.name + ".chiron.lock")
    if lock.is_symlink():
        raise ValueError("Refusing a symlink at the installer lock path")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "r+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt

                if not stream.read(1):
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("Another CHIRON installer owns this prefix") from exc
        yield


def _generation(prefix, name):
    if not isinstance(name, str) or not GEN.fullmatch(name):
        raise ValueError("Invalid installation generation")
    root = prefix / "generations" / name
    if _redirect(root) or _redirect(root.parent):
        raise ValueError("Refusing an installation directory symlink")
    return root


def _redirect(path):
    return path.is_symlink() or path.is_junction()


def _fingerprint(path):
    if path.is_symlink():
        return "link:" + os.readlink(path)
    if path.is_junction():
        return "junction:" + os.readlink(path)
    if path.is_file():
        return "sha256:" + file_hash(path)
    if path.is_dir():
        return "dir"
    return None


def _inventory(root):
    entries = {}
    for base, dirs, files in os.walk(root, followlinks=False):
        parent = Path(base)
        for name in [*files, *dirs]:
            path = parent / name
            fingerprint = _fingerprint(path)
            if fingerprint is not None:
                entries[path.relative_to(root).as_posix()] = fingerprint
        dirs[:] = [d for d in dirs if not _redirect(parent / d)]
    return entries


def _within(root, key):
    path = Path(safe_name(key))
    if _redirect(root) or any(_redirect(root / parent) for parent in path.parents):
        return None
    parent = (root / path).parent.resolve()
    return root / path if parent.is_relative_to(root.resolve()) else None


def _integrity(root, receipt):
    if not isinstance(receipt, dict) or not root.is_dir() or _redirect(root):
        return ["ownership receipt or directory"]
    damaged = []
    for key, expected in receipt.items():
        if key.endswith((".pyc", ".pyo")) or expected == "dir":
            continue
        path = _within(root, key)
        if path is None or _fingerprint(path) != expected:
            damaged.append(key)
    return damaged


def _owned_remove(root, inventory):
    if not root.exists() or _redirect(root):
        return
    directories = []
    for key, expected in inventory.items():
        path = _within(root, key)
        if path is None:
            continue
        if expected == "dir":
            directories.append(path)
        elif _fingerprint(path) == expected:
            if path.is_junction():
                path.rmdir()
            else:
                path.unlink()
    for path in sorted([*directories, root], key=lambda item: len(item.parts), reverse=True):
        if not _redirect(path) and path.is_dir() and not any(path.iterdir()):
            path.rmdir()


def _python_cmd(python, args, *, allow_fail=False, cwd=None, timeout=180, client_scope=None):
    env = local_environment(client=True)
    if client_scope is not None:
        for key in CLIENT_HOME_VARS:
            env.pop(key, None)
            if client_scope.get(key):
                env[key] = client_scope[key]
    proc = subprocess.run(
        [str(python), "-I", "-B", *map(str, args)],
        cwd=cwd or python.parent,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )
    if proc.returncode and not allow_fail:
        detail = ""
        try:
            error = json.loads(proc.stderr or proc.stdout)
            if isinstance(error, dict):
                detail = (
                    " (" + str(error.get("error", error.get("code", "CHECK_FAILED")))[:80] + ")"
                )
        except ValueError:
            pass
        step = (
            "package metadata" if args[0] == "-c" else str(args[1]) if len(args) > 1 else "startup"
        )
        raise ValueError("CHIRON runtime check failed: " + step + detail)
    return proc


def _chiron(python, data, args, *, allow_fail=False):
    return _python_cmd(python, ["-m", "chiron", "--data-dir", data, *args], allow_fail=allow_fail)


def _verify_stage(python, profile, data, *, probe=True):
    version = _python_cmd(python, ["-m", "chiron", "--version"]).stdout.strip()
    _chiron(python, data, ["init-sample"])
    check = _chiron(python, data, ["search", "--limit", "1"])
    parsed = json.loads(check.stdout)
    if not isinstance(parsed, dict) or not parsed.get("items"):
        raise ValueError("Fresh installation did not return a sample notice")
    if profile != "core" and probe:
        doctor = json.loads(_chiron(python, data, ["doctor", "--json", "--probe"]).stdout)
        if doctor.get("ok") is not True or doctor.get("probe", {}).get("status") != "passed":
            raise ValueError(
                "The staged MCP runtime failed its public scholarship search and evidence check"
            )
    return version


def _router(prefix, repair=False):
    env = prefix / "venv"
    receipt = prefix / "ownership/launcher.json"
    if env.exists():
        existing = _read(receipt)
        if isinstance(existing, dict) and not _integrity(env, existing):
            return
        if not repair:
            raise ValueError("Stable launcher was modified; run repair")
        # Preserve every changed or added file before regenerating this small venv.
        backup = prefix / "backups" / (uuid.uuid4().hex + "-launcher")
        backup.parent.mkdir(mode=0o700, exist_ok=True)
        env.rename(backup)
        try:
            _router(prefix)
        except BaseException:
            if env.exists():
                shutil.rmtree(env)
            backup.rename(env)
            raise
        return backup
    venv.EnvBuilder(with_pip=False).create(env)
    python = executable(env)
    site_dir = Path(
        _python_cmd(
            python, ["-c", "import sysconfig; print(sysconfig.get_path('purelib'))"]
        ).stdout.strip()
    )
    if not site_dir.resolve().is_relative_to(env.resolve()):
        raise ValueError("Unexpected virtual environment layout")
    (site_dir / "_chiron_router.py").write_text(
        ROUTER_CODE.replace("PREFIX", repr(str(prefix))), encoding="utf-8"
    )
    (site_dir / "chiron-router.pth").write_text("import _chiron_router\n", encoding="utf-8")
    _save(prefix / "ownership/launcher.json", _inventory(env))


def _pip_profile(python, wheel, args):
    profile = args.profile
    extras = {"core": "", "mcp": "mcp", "dev": "mcp,dev"}[profile]
    if extras and args.offline:
        lock, _ = checked_lock(args.wheelhouse, args.lock_sha256)
        pip_command(
            python,
            "install",
            "--no-compile",
            "--no-index",
            "--only-binary=:all:",
            "--find-links",
            lock.parent,
            "--require-hashes",
            "--no-deps",
            "-r",
            lock,
        )
    if not extras or args.offline:
        pip_command(python, "install", "--no-compile", "--no-index", "--no-deps", wheel)
    else:
        constraints = ROOT / "configs/distribution-constraints.txt"
        pins = ["--constraint", constraints] if constraints.is_file() else []
        pip_command(
            python,
            "install",
            "--no-compile",
            "--only-binary=:all:",
            *pins,
            str(wheel) + "[" + extras + "]",
        )
    pip_command(python, "check")
    if extras:
        _python_cmd(python, [ROOT / "scripts/install_data.py", "dependencies", *extras.split(",")])


def _kit_target():
    major, minor = sys.version_info[:2]
    if (
        sys.implementation.name == "cpython"
        and (major, minor) in {(3, 12), (3, 14), (3, 15)}
        and sys.platform == "darwin"
        and platform.machine().lower() == "arm64"
    ):
        return f"macos-arm64-cp{major}{minor}"
    return None


def _use_kit(source, info, staging, prefix, args):
    if args.profile == "core" or args.wheelhouse or args.lock_sha256:
        return
    path = staging / "embedded"
    kit = embedded_kit(source, info, path, target=_kit_target())
    if not kit:
        return
    lock_sha, pins = kit
    if args.profile == "dev" and "ruff" not in pins:
        if args.offline:
            raise ValueError(
                "The bundled kit is for MCP; provide a dev wheelhouse and its trusted lock SHA-256"
            )
        return
    parent = prefix / "wheelhouses"
    parent.mkdir(mode=0o700, exist_ok=True)
    retained = parent / lock_sha
    receipt = prefix / "ownership" / ("kit-" + lock_sha + ".json")
    if retained.exists() or retained.is_symlink():
        if _integrity(retained, _read(receipt)):
            raise ValueError("The cached dependency kit failed its integrity check")
    else:
        # Create under the prefix, which may be on a different volume than the input.
        with tempfile.TemporaryDirectory(prefix=".kit-", dir=parent) as tmp:
            fresh = Path(tmp) / "kit"
            shutil.copytree(path, fresh)
            _save(receipt, _inventory(fresh))
            fresh.rename(retained)
    args.offline = True
    args.wheelhouse = retained
    args.lock_sha256 = lock_sha


def _prepare(prefix, selected_wheel, args):
    name = uuid.uuid4().hex
    own = prefix / "ownership" / (name + ".json")
    target = _generation(prefix, name)
    _save(prefix / "staging.json", {"generation": name})
    target.mkdir(mode=0o700, parents=True)
    try:
        selected, info = selected_wheel
        wheel = target / "wheel" / selected.name
        wheel.parent.mkdir()
        shutil.copyfile(selected, wheel)
        env = target / "env"
        venv.EnvBuilder(with_pip=True).create(env)
        python = executable(env)
        _pip_profile(python, wheel, args)
        with tempfile.TemporaryDirectory(prefix="chiron-install-smoke-") as temp:
            version = _verify_stage(python, args.profile, Path(temp))
        if info["version"] != version:
            raise ValueError("Installed wheel version disagrees with metadata")
        _save(own, _inventory(target))
        return name, info
    except BaseException:
        # This random staging generation has never been exposed to clients.
        shutil.rmtree(target, ignore_errors=True)
        own.unlink(missing_ok=True)
        (prefix / "staging.json").unlink(missing_ok=True)
        raise


def _client(program, action, entry, prefix, data, *, preview=False):
    call = [
        "-m",
        "chiron.client_config",
        action,
        entry["client"],
        "--scope",
        entry["scope"],
        "--project-dir",
        entry["project_dir"],
        "--state-dir",
        prefix / "client-state",
        "--python",
        executable(prefix / "venv"),
        "--data-dir",
        data,
    ]
    if entry.get("home"):
        call += ["--home", entry["home"]]
    if preview:
        # The managed runtime need not exist yet. Use the same read-only planner
        # shipped beside this installer without importing code from the caller's cwd.
        call = [
            "-c",
            "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); "
            "runpy.run_module('chiron.client_config',run_name='__main__')",
            str(ROOT / "src"),
            *call[2:],
        ]
    process = _python_cmd(program, call, client_scope=entry.get("client_scope"), allow_fail=True)
    if process.returncode:
        try:
            failure = json.loads(process.stderr)
        except ValueError:
            failure = {}
        code = failure.get("error") if isinstance(failure, dict) else None
        safe_code = (
            code if isinstance(code, str) and re.fullmatch("[A-Z_]{1,64}", code) else "CHECK_FAILED"
        )
        raise ValueError(f"{entry['client']} client {action} failed ({safe_code})")
    result = json.loads(process.stdout)
    if entry.get("config_path") and result["config_path"] != entry["config_path"]:
        raise ValueError("Client configuration location changed since registration")
    return result


def _detection(requested):
    if "auto" in (requested or []):
        if requested != ["auto"]:
            raise ValueError("--client auto must identify exactly one client; use it alone")
        # Installation paths and credentials do not identify the calling AI session.
        sessions = {
            "codex": bool(os.environ.get("CODEX_THREAD_ID") or os.environ.get("CODEX_SESSION_ID")),
            "claude": os.environ.get("CLAUDECODE", "").lower() in {"1", "true"},
            "gemini": os.environ.get("GEMINI_CLI", "").lower() in {"1", "true"},
        }
        active = [name for name, found in sessions.items() if found]
        if len(active) != 1:
            raise ValueError(
                "Cannot identify one current AI client. Supply --client codex, claude, "
                "gemini or antigravity for the active local client. Desktop plugin installs "
                "use the desktop package; a web chat needs a local execution environment."
            )
        return {active[0]: True}
    if "all" in (requested or []):
        found = {name: shutil.which(binary) is not None for name, binary in CLIENT_BINARIES.items()}
        if not any(found.values()) and requested == ["all"]:
            raise ValueError("No supported client CLI found on PATH; select the intended client")
        return found
    return {}


def _clients(args):
    available = getattr(args, "client_detection", {})
    names = [name for name in args.client or [] if name not in {"all", "auto"}]
    names += [name for name, present in available.items() if present]
    if args.scope == "local" and any(name != "claude" for name in names):
        raise ValueError("Only Claude Code supports local scope; select --scope project or user")
    return [
        {
            "client": value,
            "scope": args.scope,
            "client_scope": {k: os.environ.get(k) for k in CLIENT_HOME_VARS}
            if not args.client_home
            else {},
            "project_dir": str(args.project_dir.absolute()),
            "home": str(args.client_home.absolute()) if args.client_home else None,
        }
        for value in dict.fromkeys(names)
    ]


def _guard(prefix):
    marker = _read(prefix / "owner.json")
    if not marker:
        if prefix.exists() and (not prefix.is_dir() or any(prefix.iterdir())):
            raise ValueError("Choose an empty prefix; existing contents are not CHIRON-owned")
        return False
    if marker.get("manager") != OWNER or marker.get("prefix") != str(prefix):
        raise ValueError("This prefix has a different owner or has moved")
    for name in (
        "venv",
        "generations",
        "ownership",
        "backups",
        "client-state",
        "wheelhouses",
        "revisions",
    ):
        if _redirect(prefix / name):
            raise ValueError("Refusing a symlink inside the installation prefix")
    return True


def _state(prefix):
    state = _read(prefix / "current.json")
    if state is not None:
        _generation(prefix, state.get("generation"))
        if state.get("manager") != OWNER:
            raise ValueError("Unexpected installation state")
    return state


def _python_for(prefix, state):
    return executable(_generation(prefix, state["generation"]) / "env")


def _entries_union(old, more):
    result = {}
    for entry in [*old, *more]:
        # A user-scoped registration has one target regardless of the checkout
        # the agent was working in when the user requested installation again.
        key = (entry["client"], entry["scope"], entry["config_path"])
        if entry["scope"] == "local":
            key = (*key, entry["project_dir"])
        result.setdefault(key, entry)
    return list(result.values())


def _cleanup_generation(prefix, name):
    root = _generation(prefix, name)
    inventory = prefix / "ownership" / (name + ".json")
    saved = _read(inventory)
    if isinstance(saved, dict):
        _owned_remove(root, saved)
        if not root.exists():
            inventory.unlink(missing_ok=True)


def _finish_uninstall(prefix):
    for own in sorted((prefix / "ownership").glob("*.json")):
        if GEN.fullmatch(own.stem):
            _cleanup_generation(prefix, own.stem)
        elif re.fullmatch("kit-[0-9a-f]{64}", own.stem):
            target = prefix / "wheelhouses" / own.stem.removeprefix("kit-")
            _owned_remove(target, _read(own))
            if not target.exists():
                own.unlink()
    receipt = prefix / "ownership/launcher.json"
    if receipt.exists():
        _owned_remove(prefix / "venv", _read(receipt))
        if not (prefix / "venv").exists():
            receipt.unlink()


def _recover_stage(prefix):
    path = prefix / "staging.json"
    staged = _read(path)
    if not staged:
        return
    target = _generation(prefix, staged["generation"])
    active = _state(prefix)
    if target.exists() and (not active or staged["generation"] != active["generation"]):
        # An interrupted pip run has no complete ownership receipt. Preserve the
        # unpublished directory intact so another person's added files cannot be lost.
        archive = prefix / "backups"
        archive.mkdir(mode=0o700, exist_ok=True)
        target.rename(archive / (staged["generation"] + "-interrupted"))
    path.unlink()


def _schema(program, action, data):
    # This helper imports the engine from the candidate or previous venv, never from the checkout.
    return json.loads(_python_cmd(program, [ROOT / "scripts/install_data.py", action, data]).stdout)


def _activate_data(program, data, profile, *, rehearsal=False):
    _schema(program, "rehearse" if rehearsal else "migrate", data)
    _chiron(program, data, ["init-sample"])
    flags = ["doctor", "--json"]
    if profile != "core":
        flags.append("--probe")
    report = json.loads(_chiron(program, data, flags).stdout)
    if report.get("ok") is not True:
        raise ValueError("The active runtime could not verify the selected data")
    return report


def _commit_record(prefix, record):
    record["phase"] = "committed"
    _save(prefix / "pending.json", record)
    (prefix / "pending.json").unlink()


def _recover(prefix, *, resume=True):
    record = _read(prefix / "pending.json")
    if not record:
        return
    before, after = record["before"], record["after"]
    if _state(prefix) == after and record.get("phase") == "committed":
        if after is None:
            _finish_uninstall(prefix)
        (prefix / "pending.json").unlink()
        return
    if after and record["phase"] == "applying_data" and _state(prefix) == after:
        data = Path(after["data_dir"])
        selected = _python_for(prefix, after)
        if resume:
            try:
                _activate_data(selected, data, after["profile"])
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            else:
                _commit_record(prefix, record)
                return
        if before:
            # Each DB's migration is transactional. If a process died between DBs,
            # roll forward on the next call. Never overwrite later changes with a backup.
            try:
                observed = _schema(selected, "plan", data)
                if observed != record["prior_schemas"]:
                    fallback = _schema(_python_for(prefix, before), "plan", data)
                    if any(v["current"] != v["expected"] for v in fallback.values()):
                        raise ValueError("Incompatible previous schema")
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                raise ValueError(
                    "Schema recovery is pending; the previous runtime and backups are retained. Resolve the database or runtime error and rerun repair."
                ) from error
    program = _python_for(prefix, after or before)
    for op in reversed(record.get("client_changes", [])):
        if op.get("reverted"):
            continue
        if op["changed"] is True:
            probe = _client(program, "probe", op["entry"], prefix, (after or before)["data_dir"])
            if probe["status"] == op["previous"]:
                continue
            _client(program, "restore", op["entry"], prefix, (after or before)["data_dir"])
        elif op["changed"] is None:
            # If a process stopped inside the adapter, inspect its durable receipt first.
            current = _client(program, "probe", op["entry"], prefix, (after or before)["data_dir"])
            target = "absent" if op["action"] == "unregister" else "managed"
            if current["status"] == "recovery_pending":
                changed = _client(
                    program, op["action"], op["entry"], prefix, (after or before)["data_dir"]
                )
                current = _client(
                    program, "probe", op["entry"], prefix, (after or before)["data_dir"]
                )
                if changed.get("changed"):
                    current["status"] = target
            if current["status"] == target and op["previous"] != target:
                _client(program, "restore", op["entry"], prefix, (after or before)["data_dir"])
        op["reverted"] = True
        _save(prefix / "pending.json", record)
    if before:
        _save(prefix / "current.json", before)
    else:
        (prefix / "current.json").unlink(missing_ok=True)
    (prefix / "pending.json").unlink()
    if (
        after
        and record.get("new_generation")
        and (not before or before["generation"] != after["generation"])
    ):
        _cleanup_generation(prefix, after["generation"])


def _apply_clients(prefix, program, data, record, entries, action):
    registered = []
    for entry in entries:
        current = _client(program, "probe", entry, prefix, data)
        entry = {**entry, "config_path": current["config_path"]}
        # Older adapters already handle healthy and absent registrations through
        # register. A missing entry with a surviving ownership receipt needs repair.
        operation = "register" if action == "repair" and current["status"] != "conflict" else action
        op = {"entry": entry, "action": operation, "previous": current["status"], "changed": None}
        record["client_changes"].append(op)
        _save(prefix / "pending.json", record)
        result = _client(program, operation, entry, prefix, data)
        op["status"] = result["status"]
        op["changed"] = bool(result.get("changed"))
        _save(prefix / "pending.json", record)
        if result["status"] in {"registered", "already_registered"}:
            registered.append(entry)
    return registered


def _abi():
    return [
        sys.implementation.name,
        sys.implementation.cache_tag,
        sysconfig.get_platform(),
        platform.machine(),
    ]


def _sqlite_backup(db, path):
    if db.is_symlink() or not db.is_file():
        raise ValueError("Expected a regular database file")

    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    deadline = time.monotonic() + 45

    def progress(_status, _left, _pages):
        if time.monotonic() > deadline:
            raise ValueError("Database backup timed out; the previous runtime remains available")

    try:
        with (
            closing(
                sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True, timeout=5)
            ) as original,
            closing(sqlite3.connect(path)) as backup,
        ):
            original.backup(backup, pages=256, progress=progress)
            if backup.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("The database backup failed its integrity check")
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def _public_backup(prefix, data, unique):
    db = data / "public.sqlite3"
    if not db.exists() and not db.is_symlink():
        return None
    parent = prefix / "backups"
    parent.mkdir(exist_ok=True, mode=0o700)
    return _sqlite_backup(db, parent / (unique + "-public.sqlite3"))


def _rehearse(prefix, program, data, name, profile, plan):
    backup = _public_backup(prefix, data, name)
    pending_private = plan.get("private", {})
    private_upgrade = pending_private.get("current") != pending_private.get("expected")
    if backup or private_upgrade:
        with tempfile.TemporaryDirectory(
            prefix=".chiron-upgrade-", dir=data if private_upgrade else None
        ) as temp:
            trial = Path(temp)
            if backup:
                shutil.copyfile(backup, trial / "public.sqlite3")
            if private_upgrade:
                _sqlite_backup(data / "private.sqlite3", trial / "private.sqlite3")
            _activate_data(program, trial, profile, rehearsal=True)
    return backup


def _registered_output(prefix, state):
    return {
        "installed": state is not None,
        "status": "recovery_pending"
        if (prefix / "pending.json").exists()
        else ("installed" if state else "not_installed"),
        "prefix": str(prefix),
        "python": str(executable(prefix / "venv")),
        "pending": (prefix / "pending.json").is_file(),
        "state": state,
    }


def _status(prefix, doctor, args):
    if not prefix.exists():
        data = _registered_output(prefix, None)
        return (1 if doctor else 0), data
    _guard(prefix)
    state = _state(prefix)
    result = _registered_output(prefix, state)
    if not state or not doctor:
        return (int(doctor and state is None), result)
    issues = _integrity(
        _generation(prefix, state["generation"]),
        _read(prefix / "ownership" / (state["generation"] + ".json")),
    )
    issues += _integrity(prefix / "venv", _read(prefix / "ownership/launcher.json"))
    if issues:
        return 1, result | {
            "ok": False,
            "reason": "runtime_integrity",
            "affected_files": len(issues),
            "first": issues[:3],
        }
    stable = executable(prefix / "venv")
    if not stable.is_file():
        return 1, result | {"ok": False, "reason": "stable_launcher_missing"}
    data = Path(state["data_dir"])
    if state["profile"] == "core":
        tested = _chiron(stable, data, ["doctor", "--json"], allow_fail=True)
        diagnostic = json.loads(tested.stdout or "{}")
        public = diagnostic.get("checks", {}).get("public_database", {})
        result.update(ok=public.get("ok") is True, diagnostic={"public_database": public})
    else:
        tested = _chiron(stable, data, ["doctor", "--json", "--probe"], allow_fail=True)
        result["ok"] = not tested.returncode
        result["diagnostic"] = json.loads(tested.stdout or "{}")
    registrations = []
    for entry in state["clients"]:
        try:
            inspected = _client(stable, "probe", entry, prefix, data)
        except (OSError, ValueError, subprocess.SubprocessError):
            inspected = {"status": "unreadable"}
        valid = inspected["status"] == "managed" and not inspected.get("other_scope_conflicts")
        registrations.append(
            {
                "client": entry["client"],
                "scope": entry["scope"],
                "ok": valid,
                "status": inspected["status"],
                "cli_on_path": inspected.get("client_available"),
            }
        )
    result["registrations"] = registrations
    result["ok"] = result["ok"] and all(row["ok"] for row in registrations)
    return (int(not result["ok"]), result)


def _rollback(prefix, previous, data):
    name = previous.get("previous_generation")
    if not name:
        raise ValueError("There is no previous generation to restore")
    root = _generation(prefix, name)
    old = _read(prefix / "revisions" / (name + ".json"))
    if not old or old.get("generation") != name or old.get("data_dir") != str(data):
        raise ValueError("Previous installation metadata is missing or incompatible")
    if _integrity(root, _read(prefix / "ownership" / (name + ".json"))):
        raise ValueError("Previous generation failed its integrity check")
    if old["profile"] == "core" and previous["clients"]:
        raise ValueError("A core-only rollback cannot serve the registered MCP clients")
    for entry in previous["clients"]:
        # A newer adapter such as Antigravity may not exist in a prior wheel.
        # Verify that the restored runtime can maintain every retained registration.
        _client(_python_for(prefix, old), "probe", entry, prefix, data)
    schemas = _schema(_python_for(prefix, old), "plan", data)
    if any(entry["current"] != entry["expected"] for entry in schemas.values()):
        raise ValueError("The previous runtime cannot read the current public and private schemas")
    _router(prefix)
    target = {**old, "previous_generation": previous["generation"], "clients": previous["clients"]}
    program = _python_for(prefix, target)
    backup = _public_backup(prefix, data, uuid.uuid4().hex)
    if not backup:
        raise ValueError("The existing public database is missing")
    checks = ["doctor", "--json"]
    if old["profile"] != "core":
        checks.append("--probe")
    with tempfile.TemporaryDirectory(prefix="chiron-rollback-check-") as trial:
        shutil.copyfile(backup, Path(trial) / "public.sqlite3")
        _chiron(program, Path(trial), checks)
    _save(prefix / "revisions" / (previous["generation"] + ".json"), previous)
    record = {"before": previous, "after": target, "phase": "switch", "client_changes": []}
    _save(prefix / "pending.json", record)
    try:
        _save(prefix / "current.json", target)
        _chiron(executable(prefix / "venv"), data, checks)
        record["phase"] = "committed"
        _save(prefix / "pending.json", record)
        (prefix / "pending.json").unlink()
    except BaseException:
        _recover(prefix)
        raise
    return 0, _registered_output(prefix, target) | {
        "operation": "rollback",
        "public_backup": str(backup),
    }


def _managed(args):
    args.client_detection = _detection(args.client)
    requested = _clients(args)
    if args.client and args.action in {
        "uninstall",
        "rollback",
        "status",
        "doctor",
        "refresh-public",
    }:
        raise ValueError("This runtime-wide operation does not accept a client filter")
    default_runtime, default_data = default_locations()
    if os.environ.get("CHIRON_DATA_DIR", "").strip():
        default_data = Path(os.environ["CHIRON_DATA_DIR"])
    prefix = (args.prefix or default_runtime).expanduser().absolute()
    if _redirect(prefix) or prefix == prefix.parent or prefix == Path.home():
        raise ValueError("Choose a dedicated runtime prefix")
    prefix = prefix.resolve()
    if args.action in {"status", "doctor"}:
        return _status(prefix, args.action == "doctor", args)
    if (
        args.action == "uninstall"
        and not (prefix / "current.json").exists()
        and not (prefix / "pending.json").exists()
        and not (prefix / "staging.json").exists()
    ):
        if prefix.exists():
            _guard(prefix)
        return 0, _registered_output(prefix, None)
    initial = _state(prefix) if _guard(prefix) else None
    data = (
        (args.data_dir or (Path(initial["data_dir"]) if initial else default_data))
        .expanduser()
        .absolute()
    )
    if (
        _redirect(data)
        or not (data.is_dir() or not data.exists())
        or data.resolve().is_relative_to(prefix)
        or prefix.is_relative_to(data.resolve())
    ):
        raise ValueError("Keep the runtime and data in separate directories")
    data = data.resolve()
    if initial and data != Path(initial["data_dir"]):
        raise ValueError("The existing installation uses a different data directory")
    if args.action == "refresh-public":
        if not initial or (prefix / "pending.json").exists() or (prefix / "staging.json").exists():
            raise ValueError("Public refresh needs a completed managed installation at this prefix")
        if args.dry_run:
            return 0, {"status": "planned", "action": args.action, "data_dir": str(data)}
        if os.environ.get("CHIRON_FREEZE") == "1":
            raise ValueError("CHIRON_FREEZE disables public collection")
        with _lock(prefix):
            if (
                _state(prefix) != initial
                or (prefix / "pending.json").exists()
                or (prefix / "staging.json").exists()
            ):
                raise ValueError("Installation changed. Check status before public refresh")
            target = _generation(prefix, initial["generation"])
            if _integrity(target, _read(prefix / "ownership" / (initial["generation"] + ".json"))):
                raise ValueError(
                    "Installed runtime integrity check failed. Run repair before public refresh"
                )
            proc = _chiron(_python_for(prefix, initial), data, ["refresh-public"], allow_fail=True)
            try:
                result = json.loads(proc.stdout or proc.stderr)
            except json.JSONDecodeError:
                raise ValueError(
                    "The installed runtime did not return a refresh report. Check its version and update if needed"
                ) from None
            return proc.returncode, result
    if args.dry_run:
        targets = requested
        if initial and args.action in {"repair", "uninstall"} and not requested:
            targets = initial["clients"]
        client_plans = []
        for entry in targets:
            plan = _client(Path(sys.executable), "plan", entry, prefix, data, preview=True)
            client_plans.append(
                {**entry, **{key: plan[key] for key in ("config_path", "status", "collision")}}
            )
        return 0, {
            "status": "planned",
            "action": args.action,
            "prefix": str(prefix),
            "data_dir": str(data),
            "profile": args.profile or (initial["profile"] if initial else "mcp"),
            "clients": client_plans,
            "client_detection": args.client_detection,
            "source": str(args.source or (initial["source"] if initial else ROOT)),
            "python": str(executable(prefix / "venv")),
            "preserve_data": True,
        }
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ValueError("CHIRON_FREEZE disables runtime and sample modifications")
    if args.action == "uninstall" and not args.yes:
        raise ValueError("Uninstall removes managed runtime files; pass --yes to confirm")
    with _lock(prefix):
        owned = _guard(prefix)
        if not owned:
            if args.action in {"update", "repair", "rollback", "uninstall"}:
                raise ValueError("No managed installation at this prefix")
            prefix.mkdir(parents=True, exist_ok=True, mode=0o700)
            _save(prefix / "owner.json", {"manager": OWNER, "prefix": str(prefix)})
        _recover(prefix)
        _recover_stage(prefix)
        previous = _state(prefix)
        if args.action == "uninstall" and not previous:
            return 0, _registered_output(prefix, None)
        if args.action in {"repair", "update", "rollback"} and not previous:
            raise ValueError("No active managed generation")
        if previous and data != Path(previous["data_dir"]):
            raise ValueError("Data path changed while waiting for the install lock")
        if args.action == "rollback":
            if args.source or args.profile or args.client or args.sha256:
                raise ValueError("Rollback restores the recorded runtime and client scope")
            return _rollback(prefix, previous, data)
        if args.action == "uninstall":
            record = {"before": previous, "after": None, "phase": "config", "client_changes": []}
            _save(prefix / "pending.json", record)
            try:
                _apply_clients(
                    prefix,
                    _python_for(prefix, previous),
                    data,
                    record,
                    previous["clients"],
                    "unregister",
                )
                (prefix / "current.json").unlink()
                record["phase"] = "committed"
                _save(prefix / "pending.json", record)
            except BaseException:
                _recover(prefix)
                raise
            _finish_uninstall(prefix)
            (prefix / "pending.json").unlink(missing_ok=True)
            return 0, {
                "status": "uninstalled",
                "data_dir": str(data),
                "data_preserved": True,
                "retained_backups": str(prefix / "backups"),
                "prefix": str(prefix),
            }
        if previous and previous["abi"] != _abi():
            raise ValueError(
                "Run maintenance with the installation's Python major/minor and architecture"
            )
        args.profile = args.profile or (previous["profile"] if previous else "mcp")
        if args.profile == "core" and (requested or (previous and previous["clients"])):
            raise ValueError("Client registration requires an MCP-enabled profile")
        if args.action == "repair" and previous:
            source = _generation(prefix, previous["generation"]) / "wheel" / previous["wheel"]
            if args.source:
                source = args.source
            else:
                args.sha256 = previous["sha256"]
        else:
            source = args.source or (Path(previous["source"]) if previous else ROOT)
        source = Path(source).expanduser().resolve(strict=True)
        if args.wheelhouse or args.lock_sha256 or (previous and previous.get("offline")):
            args.offline = True
        reuse_kit = (
            previous and previous.get("offline") and not args.wheelhouse and not args.lock_sha256
        )
        if reuse_kit and args.action == "repair":
            args.wheelhouse = Path(previous["wheelhouse"])
            args.lock_sha256 = previous["lock_sha256"]
        with tempfile.TemporaryDirectory(prefix="chiron-verified-source-") as temp:
            wheel, info = select_wheel(
                source,
                Path(temp),
                expected_sha=args.sha256,
                offline=args.offline,
                wheelhouse=args.wheelhouse,
                lock_sha=args.lock_sha256,
            )
            if previous and args.action in {"install", "update"}:
                Version = packaging_class("version", "Version")
                if Version(info["version"]) < Version(previous["version"]):
                    raise ValueError(
                        "Select a newer version, or use rollback for a verified previous generation"
                    )
            if args.action == "repair" and info["sha256"] != previous["sha256"]:
                raise ValueError(
                    "Repair requires the installed wheel digest; use update for a different build"
                )
            _use_kit(source, info, Path(temp), prefix, args)
            if reuse_kit and not args.wheelhouse:
                args.wheelhouse = Path(previous["wheelhouse"])
                args.lock_sha256 = previous["lock_sha256"]
            if args.offline and args.profile != "core":
                checked_lock(args.wheelhouse, args.lock_sha256)
            same = bool(
                previous
                and previous["sha256"] == info["sha256"]
                and previous["profile"] == args.profile
                and args.action != "repair"
            )
            if same:
                name = previous["generation"]
                if _integrity(
                    _generation(prefix, name), _read(prefix / "ownership" / (name + ".json"))
                ):
                    raise ValueError("Installed generation failed its integrity check; run repair")
            else:
                name, info = _prepare(prefix, (wheel, info), args)
        current = {
            "manager": OWNER,
            **info,
            "abi": _abi(),
            "data_dir": str(data),
            "profile": args.profile,
            "offline": bool(args.offline and args.profile != "core"),
            "wheelhouse": str(Path(args.wheelhouse).resolve())
            if args.offline and args.wheelhouse
            else None,
            "lock_sha256": args.lock_sha256 if args.offline else None,
            "source": previous["source"]
            if args.action == "repair" and not args.source
            else str(source),
            "generation": name,
            "previous_generation": (
                previous.get("previous_generation")
                if previous and name == previous["generation"]
                else previous["generation"]
                if previous
                else None
            ),
            "clients": list(previous["clients"]) if previous else [],
        }
        program = _python_for(prefix, current)
        record = {
            "before": previous,
            "after": current,
            "phase": "config",
            "client_changes": [],
            "new_generation": not same,
        }
        _save(prefix / "pending.json", record)
        (prefix / "staging.json").unlink(missing_ok=True)
        backup = None
        try:
            launcher_backup = _router(prefix, repair=args.action == "repair" or not previous)
            if args.action == "repair":
                targets = requested or current["clients"]
                confirmed = _apply_clients(prefix, program, data, record, targets, "repair")
            else:
                confirmed = _apply_clients(prefix, program, data, record, requested, "register")
            current["clients"] = _entries_union(current["clients"], confirmed)
            _save(prefix / "pending.json", record)
            plan = _schema(program, "plan", data)
            if previous is None or previous["generation"] != name:
                backup = _rehearse(prefix, program, data, name, args.profile, plan)
            record["prior_schemas"] = plan
            if previous and previous["generation"] != name:
                _save(prefix / "revisions" / (previous["generation"] + ".json"), previous)
            _save(prefix / "current.json", current)
            stable = executable(prefix / "venv")
            _python_cmd(stable, ["-m", "chiron", "--version"])
            record["phase"] = "applying_data"
            _save(prefix / "pending.json", record)
            diagnostic = _activate_data(stable, data, args.profile)
            _commit_record(prefix, record)
        except BaseException:
            _recover(prefix, resume=False)
            raise
        return 0, _registered_output(prefix, current) | {
            "operation": args.action,
            "launcher_backup": str(launcher_backup) if launcher_backup else None,
            "client_detection": args.client_detection,
            "registrations": [
                {
                    "client": op["entry"]["client"],
                    "scope": op["entry"]["scope"],
                    "status": op["status"],
                    "changed": op["changed"],
                }
                for op in record["client_changes"]
            ],
            "public_mcp_probe": diagnostic.get("probe", {"status": "not_requested"}),
            "mcp_sdk_version": diagnostic.get("checks", {}).get("mcp_sdk", {}).get("installed"),
            "skill_status": "not_checked",
            "client_e2e": "not_tested",
            "public_backup": str(backup) if backup else None,
        }


def _legacy(args):
    if args.action != "install" or args.client or args.profile not in (None, "core"):
        raise ValueError("--venv is the standalone offline core installation route")
    target = args.venv.expanduser().absolute()
    if target.exists() or target.is_symlink():
        raise ValueError("Choose a new virtual environment path")
    with tempfile.TemporaryDirectory(prefix="chiron-core-wheel-") as temp:
        wheel, info = select_wheel(
            args.source or ROOT,
            Path(temp),
            expected_sha=args.sha256,
            offline=True,
            wheelhouse=args.wheelhouse,
            lock_sha=args.lock_sha256,
        )
        if args.dry_run:
            return 0, info | {"status": "planned", "venv": str(target)}
        target.parent.mkdir(exist_ok=True, parents=True)
        target.mkdir(mode=0o700)
        try:
            venv.EnvBuilder(with_pip=True).create(target)
            pip_command(
                executable(target), "install", "--no-index", "--no-deps", "--no-compile", wheel
            )
            _python_cmd(executable(target), ["-m", "chiron", "--version"])
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
    return 0, info | {"status": "installed", "venv": str(target), "profile": "core"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        nargs="?",
        default="install",
        choices=(
            "install",
            "update",
            "repair",
            "rollback",
            "status",
            "doctor",
            "uninstall",
            "refresh-public",
        ),
    )
    for name in ("source", "prefix", "data-dir", "venv", "wheelhouse", "client-home"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--project-dir", type=Path, default=Path.cwd())
    parser.add_argument("--profile", choices=("core", "mcp", "dev"))
    parser.add_argument("--client", action="append", choices=(*CLIENT_BINARIES, "auto", "all"))
    parser.add_argument("--scope", choices=("project", "user", "local"), default="project")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--sha256", help="Expected archive, directory manifest, or wheel SHA-256")
    parser.add_argument("--lock-sha256")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--json", action="store_true", help="Output is always structured JSON")
    args = parser.parse_args(argv)
    try:
        if sys.version_info < (3, 12):  # noqa: UP036
            raise ValueError("Python 3.12 or newer is required")
        code, result = _legacy(args) if args.venv else _managed(args)
    except (
        OSError,
        sqlite3.DatabaseError,
        ValueError,
        KeyError,
        zipfile.BadZipFile,
        subprocess.SubprocessError,
    ) as exc:
        print(
            json.dumps(
                {"ok": False, "error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False
            ),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
