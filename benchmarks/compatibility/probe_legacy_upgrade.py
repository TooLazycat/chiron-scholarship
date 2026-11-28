"""Upgrade a v0.1.0 synthetic public/private store with a local release and verify persistence."""

import argparse
import hashlib
import io
import json
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OLD_REVISION = "27aa957c3fc72259424b7bd8857b1ee42805f950"


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def snapshot(directory):
    def connect(name):
        file = directory / (name + ".sqlite3")
        return closing(sqlite3.connect(file.resolve().as_uri() + "?mode=ro", uri=True))

    with connect("public") as db:
        public_version = db.execute("PRAGMA user_version").fetchone()[0]
        rows = db.execute("SELECT id,canonical_url FROM opportunities ORDER BY id").fetchall()
        identity = hashlib.sha256()
        for identifier, url in rows:
            identity.update(f"{identifier}\t{url}\n".encode())
    with connect("private") as db:
        private_version = db.execute("PRAGMA user_version").fetchone()[0]
        counts = {
            table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("accounts", "profiles", "experiences")
        }
    return {
        "public_schema": public_version,
        "public_notices": len(rows),
        "public_id_url_sha256": identity.hexdigest(),
        "private_schema": private_version,
        "synthetic_private_rows": counts,
        "private_file_sha256": digest(directory / "private.sqlite3"),
    }


def create_old_store(repo, work, data, environment):
    archive = subprocess.run(
        ["git", "-C", repo, "archive", OLD_REVISION, "src/chiron"],
        capture_output=True,
        check=True,
        timeout=30,
    )
    historical = work / "historical"
    historical.mkdir()
    with tarfile.open(fileobj=io.BytesIO(archive.stdout)) as tar:
        tar.extractall(historical, filter="data")
    seed = """import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from chiron.demo import run
run(Path(sys.argv[2]))
"""
    subprocess.run(
        [sys.executable, "-I", "-B", "-c", seed, historical / "src", data],
        cwd=work,
        env=environment,
        capture_output=True,
        check=True,
        timeout=30,
    )


def probe(args):
    root, repo, artifact = (
        p.resolve(strict=True) for p in (args.project_root, args.history_repo, args.wheel)
    )
    if digest(artifact) != args.wheel_sha256.lower():
        raise ValueError("Wheel differs from the supplied digest")
    options = []
    if args.wheelhouse:
        house = args.wheelhouse.resolve(strict=True)
        if not args.lock_sha256 or digest(house / "requirements.lock") != args.lock_sha256.lower():
            raise ValueError("Dependency kit differs from the supplied lock digest")
        options = ["--wheelhouse", house, "--lock-sha256", args.lock_sha256]
    elif args.lock_sha256:
        raise ValueError("Supply the matching wheelhouse")
    profile = "mcp" if options else "core"
    environment = {key: value for key, value in os.environ.items() if not key.startswith("CHIRON_")}
    with tempfile.TemporaryDirectory(prefix="chiron-legacy-upgrade-") as temporary:
        work = Path(temporary)
        data, prefix, wheel = work / "existing data", work / "managed runtime", work / artifact.name
        shutil.copyfile(artifact, wheel)
        create_old_store(repo, work, data, environment)
        before = snapshot(data)

        def installer(action, parameters=()):
            operation = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    root / "scripts/install.py",
                    action,
                    "--prefix",
                    prefix,
                    *parameters,
                ],
                capture_output=True,
                cwd=work,
                env=environment,
                text=True,
                timeout=240,
            )
            if operation.returncode:
                raise RuntimeError(f"Managed {action} exited {operation.returncode}")
            return json.loads(operation.stdout)

        flags = [
            "--profile",
            profile,
            "--offline",
            "--source",
            wheel,
            "--sha256",
            args.wheel_sha256,
            "--data-dir",
            data,
            *options,
        ]
        first = installer("install", flags)
        after = snapshot(data)
        doctor = installer("doctor")
        repeat = installer("install", flags)
        if before["public_schema"] != 1 or before["synthetic_private_rows"]["accounts"] != 2:
            raise RuntimeError("The historical demo produced an unexpected database")
        if before | {"public_schema": 6} != after or snapshot(data) != after:
            raise RuntimeError("Upgrading changed the expected public IDs or private file")
        if not doctor["ok"] or first["state"]["generation"] != repeat["state"]["generation"]:
            raise RuntimeError("The reused installation failed diagnosis or changed generations")
        backup_uri = Path(first["public_backup"]).resolve().as_uri() + "?mode=ro"
        with closing(sqlite3.connect(backup_uri, uri=True)) as backup:
            backup_version = backup.execute("PRAGMA user_version").fetchone()[0]
        if backup_version != before["public_schema"]:
            raise RuntimeError("The original public schema is missing from the backup")
        protocol = doctor["diagnostic"].get("probe", {})
        if profile == "mcp" and not (
            protocol.get("initialized_sessions") == 2 and len(protocol.get("called_tools", [])) == 7
        ):
            raise RuntimeError("The seven public MCP tools did not complete")
        return {
            "python": platform.python_version(),
            "platform": sys.platform,
            "architecture": platform.machine(),
            "profile": profile,
            "wheel_sha256": args.wheel_sha256.lower(),
            "lock_sha256": args.lock_sha256,
            "historical_revision": OLD_REVISION,
            "before": before,
            "after": after,
            "backup_public_schema": backup_version,
            "doctor_passed": True,
            "same_generation_on_reinstall": True,
            "mcp_initialized_sessions": protocol.get("initialized_sessions", 0),
            "mcp_tools_called": len(protocol.get("called_tools", [])),
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=ROOT)
    parser.add_argument("--history-repo", type=Path, default=ROOT)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--wheel-sha256", required=True)
    parser.add_argument("--wheelhouse", type=Path)
    parser.add_argument("--lock-sha256")
    args = parser.parse_args()
    print(json.dumps(probe(args), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
