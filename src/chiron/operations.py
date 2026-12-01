"""Local operator diagnostics and transactionally consistent SQLite backups."""

import hashlib
import json
import os
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .core import ChironError, now
from .credentials import _private_windows_acl
from .infrastructure import KINDS, Database, installed_schema_version


def status_report(data_dir: Path) -> dict:
    """Read aggregate public state without preparing a schema or opening Career Memory."""
    result = {"ready": False, "frozen": os.environ.get("CHIRON_FREEZE") == "1"}
    try:
        store = Database(data_dir, "public", read_only=True)
        with store.transaction() as db:
            jobs = dict(db.execute("SELECT state, count(*) FROM collection_jobs GROUP BY state"))
            repairs = dict(
                db.execute("SELECT state, count(*) FROM collection_repairs GROUP BY state")
            )
            pending = db.execute(
                "SELECT count(*) FROM collection_repairs WHERE followup_state='pending'"
            ).fetchone()[0]
            active, expired = db.execute(
                "SELECT count(*), count(*) FILTER (WHERE lease_until<=?) "
                "FROM collection_jobs WHERE state='running'",
                (int(time.time()),),
            ).fetchone()
            last = db.execute(
                "SELECT max(observed_at) FROM scans WHERE json_extract(report,'$.mode')='live' "
                "AND json_extract(report,'$.status') IN ('WORKING','EMPTY_VERIFIED')"
            ).fetchone()[0]
            direct = db.execute(
                "SELECT max(observed_at) FROM scans WHERE json_extract(report,'$.mode')='live' "
                "AND json_type(report,'$.stages')='object' AND json_extract(report,'$.listing_parsed')=1 "
                "AND json_extract(report,'$.details_checked')>0"
            ).fetchone()[0]
            return {
                **result,
                "ready": True,
                "database": "ready",
                "public_schema_version": db.execute("PRAGMA user_version").fetchone()[0],
                "opportunities": db.execute("SELECT count(*) FROM opportunities").fetchone()[0],
                "collection_jobs": jobs,
                "failed_jobs": jobs.get("failed", 0),
                "pending_retries": jobs.get("retry", 0),
                "repair_states": repairs,
                "repair_followups_pending": pending,
                "valid_worker_leases": active - expired,
                "expired_worker_leases": expired,
                "last_successful_live_scan": last,
                "last_live_scan_with_native_details": direct,
            }
    except (ChironError, OSError, sqlite3.Error) as exc:
        return {**result, "database": getattr(exc, "code", "DB_UNAVAILABLE")}


def _secure_new_file(path: Path) -> None:
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(descriptor)
    try:
        if os.name == "nt":
            _private_windows_acl(path)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _snapshot(source: Database, path: Path) -> dict:
    deadline = time.monotonic() + 60

    def check_time(_status, _remaining, _pages):
        if time.monotonic() > deadline:
            raise ChironError("BACKUP_TIMEOUT", "Database backup exceeded its time budget")

    with source.transaction() as original, closing(sqlite3.connect(path)) as target:
        original.backup(target, pages=128, progress=check_time, sleep=0.025)
        version = target.execute("PRAGMA user_version").fetchone()[0]
        if (
            target.execute("PRAGMA application_id").fetchone()[0] != KINDS[source.kind]
            or target.execute("PRAGMA quick_check").fetchall() != [("ok",)]
            or target.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ChironError("BACKUP_INTEGRITY", "The copied database failed verification")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {
        "filename": path.name,
        "schema_version": version,
        "sha256": digest,
        "bytes": path.stat().st_size,
    }


def backup(data_dir: Path, destination: Path, *, include_personal: bool = False) -> dict:
    """Write a manifest last. An existing destination is never used or replaced."""
    kinds = ("public", "private") if include_personal else ("public",)
    sources = [Database(data_dir, kind, read_only=True, compatible_read=True) for kind in kinds]
    destination.mkdir(mode=0o700)
    created = []
    try:
        if os.name == "nt":
            _private_windows_acl(destination)
        files = []
        for source in sources:
            path = destination / source.path.name
            _secure_new_file(path)
            created.append(path)
            files.append(_snapshot(source, path))
        manifest = {
            "format": 1,
            "completed_at": now(),
            "consistency": "per_database",
            "files": files,
        }
        marker = destination / "manifest.json"
        _secure_new_file(marker)
        created.append(marker)
        with marker.open("w", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        return manifest
    except BaseException:
        for path in created:
            path.unlink(missing_ok=True)
        if not any(destination.iterdir()):
            destination.rmdir()
        raise


def migrate_personal(data_dir: Path, destination: Path) -> dict:
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Personal schema migration is disabled during freeze")
    report = backup(data_dir, destination, include_personal=True)
    Database(data_dir, "private")
    return {
        "backup": str(destination.resolve()),
        "private_schema_version": installed_schema_version("private"),
        "files": report["files"],
    }


def verify_backup(directory: Path) -> dict:
    """Validate a detached CHIRON snapshot before opening it as a new store."""
    if directory.is_symlink() or directory.is_junction() or not directory.is_dir():
        raise ChironError("BACKUP_INTEGRITY", "Expected a regular completed backup directory")
    marker = directory / "manifest.json"
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 8192:
        raise ChironError("BACKUP_INTEGRITY", "The completed backup manifest is missing or invalid")
    result = json.loads(marker.read_bytes())
    if (
        not isinstance(result, dict)
        or result.get("format") != 1
        or not isinstance(result.get("files"), list)
    ):
        raise ChironError("BACKUP_INTEGRITY", "Unknown backup format")
    names = [row.get("filename") for row in result["files"] if isinstance(row, dict)]
    if len(names) != len(result["files"]) or names not in (
        ["public.sqlite3"],
        ["public.sqlite3", "private.sqlite3"],
    ):
        raise ChironError("BACKUP_INTEGRITY", "Unexpected database inventory")
    for row in result["files"]:
        filename = row["filename"]
        path = directory / filename
        if (
            path.is_symlink()
            or path.is_junction()
            or not path.is_file()
            or any(
                (directory / (filename + suffix)).exists()
                or (directory / (filename + suffix)).is_symlink()
                for suffix in ("-wal", "-shm", "-journal")
            )
        ):
            raise ChironError("BACKUP_INTEGRITY", "Expected a detached database without sidecars")
        with path.open("rb") as stream:
            if path.stat().st_size != row.get("bytes") or hashlib.file_digest(
                stream, "sha256"
            ).hexdigest() != row.get("sha256"):
                raise ChironError("BACKUP_INTEGRITY", "A database differs from the saved snapshot")
        store = Database(directory, path.stem, read_only=True, compatible_read=True)
        with store.transaction() as db:
            if (
                db.execute("PRAGMA user_version").fetchone()[0] != row.get("schema_version")
                or [tuple(item) for item in db.execute("PRAGMA quick_check")] != [("ok",)]
                or db.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ChironError("BACKUP_INTEGRITY", "A database failed the integrity check")
    return {"ok": True, "files": result["files"], "includes_personal": "private.sqlite3" in names}


def restore_backup(source: Path, destination: Path) -> dict:
    checked = verify_backup(source)
    result = backup(source, destination, include_personal=checked["includes_personal"])
    verify_backup(destination)
    return result
