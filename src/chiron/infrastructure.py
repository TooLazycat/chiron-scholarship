import os
import sqlite3
import time
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path

from .core import ChironError
from .credentials import _private_windows_acl

KINDS = {"public": 1128812593, "private": 1128812594, "remote_grants": 0x43485247}
_READ_DEADLINE = ContextVar("chiron_read_deadline", default=None)
MIGRATIONS = Path(__file__).parent / "migrations"


@contextmanager
def read_deadline(deadline: float):
    """Bound read-only SQLite work for the current request and its worker threads."""
    token = _READ_DEADLINE.set(deadline)
    try:
        yield
    finally:
        _READ_DEADLINE.reset(token)


def request_deadline() -> float | None:
    """Return the monotonic deadline active in the current MCP request and its threads."""
    return _READ_DEADLINE.get()


def _migration_files(kind: str) -> list[Path]:
    paths = sorted(MIGRATIONS.glob(f"{kind}_[0-9][0-9][0-9].sql"))
    if not paths or any(path.name != f"{kind}_{n:03}.sql" for n, path in enumerate(paths, 1)):
        raise ChironError("SCHEMA_VERSION", "The installed migration sequence is incomplete")
    return paths


def installed_schema_version(kind: str) -> int:
    """Read the schema version supported by the installed migration sequence."""
    return len(_migration_files(kind))


def _apply_script(connection, path: Path) -> None:
    # executescript() commits an open transaction. Keep DDL and version updates together.
    statement = ""
    for char in path.read_text(encoding="utf-8"):
        statement += char
        if char == ";" and sqlite3.complete_statement(statement):
            connection.execute(statement)
            statement = ""
    if statement.strip():
        connection.execute(statement)


class Database:
    def __init__(
        self,
        root: Path,
        kind: str,
        *,
        read_only: bool = False,
        existing_only: bool = False,
        local_private_bootstrap: bool = False,
        compatible_read: bool = False,
    ):
        if compatible_read and not read_only:
            raise ValueError("Previous schemas may be opened only for backup")
        application_id = KINDS[kind]
        migrations = _migration_files(kind)
        self.kind = kind
        self.read_only = read_only
        self.existing_only = existing_only
        self.path = root / f"{kind}.sqlite3"
        if (
            self.path.is_symlink()
            or self.path.is_junction()
            or (self.path.exists() and not self.path.is_file())
        ):
            raise ChironError("DB_FILE", "Database path must be a regular file")
        if self.path.is_file():
            with self.transaction() as connection:
                current = connection.execute("PRAGMA user_version").fetchone()[0]
                application = connection.execute("PRAGMA application_id").fetchone()[0]
            # Normal readers can open a current database while a collector owns a write reservation.
            if application == application_id:
                if current == len(migrations) or (
                    compatible_read and 0 < current < len(migrations)
                ):
                    return
                if kind == "private" and local_private_bootstrap and 0 < current < len(migrations):
                    raise ChironError(
                        "PRIVATE_SCHEMA_UPGRADE",
                        "Back up and migrate this Career Memory with chiron-core local-migrate first",
                    )
        if self.read_only or self.existing_only:
            raise ChironError(
                "DB_UNAVAILABLE", "A prepared database with the current schema is required"
            )
        frozen = os.environ.get("CHIRON_FREEZE") == "1"
        new_local_private = local_private_bootstrap and kind == "private" and not self.path.exists()
        if frozen and not new_local_private:
            raise ChironError(
                "FROZEN", "Database creation and migrations are disabled during freeze"
            )
        try:
            root.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            if not root.is_dir():
                raise
        else:
            if os.name == "nt":
                # SQLite also creates journal files here. New application data
                # folders must grant inheritance to the current account alone.
                _private_windows_acl(root)
        flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
        if frozen:
            flags |= os.O_EXCL
        try:
            descriptor = os.open(self.path, flags | os.O_EXCL, 0o600)
        except FileExistsError as error:
            if frozen:
                raise ChironError(
                    "FROZEN", "Concurrent private initialization requires a retry"
                ) from error
            descriptor = os.open(self.path, flags & ~os.O_CREAT)
        try:
            if (
                os.name == "nt"
                and kind in {"private", "remote_grants"}
                and not os.fstat(descriptor).st_size
            ):
                # Secure the still-empty file on every initializing attempt. This also
                # closes a previous failed attempt without changing an existing database ACL.
                _private_windows_acl(self.path)
        finally:
            os.close(descriptor)
        with self.transaction(write=True) as connection:
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            application = connection.execute("PRAGMA application_id").fetchone()[0]
            if current == len(migrations) and application == application_id:
                return
            if current == 0:
                tables = connection.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                compatible = not tables and application == 0
            else:
                compatible = 0 < current <= len(migrations) and application == application_id
            if not compatible:
                raise ChironError("SCHEMA_VERSION", "Database or schema version is incompatible")
            for version, migration in enumerate(migrations[current:], current + 1):
                _apply_script(connection, migration)
                connection.execute(f"PRAGMA user_version = {version}")
            connection.execute(f"PRAGMA application_id = {application_id}")
            if os.environ.get("CHIRON_FREEZE") == "1" and not (frozen and new_local_private):
                raise ChironError("FROZEN", "Schema changes are disabled during freeze")

    @property
    def _frozen(self) -> bool:
        return (self.kind in {"public", "remote_grants"} or self.existing_only) and os.environ.get(
            "CHIRON_FREEZE"
        ) == "1"

    @contextmanager
    def transaction(self, *, write: bool = False):
        if self.read_only and write:
            raise ChironError("READ_ONLY", "This database connection permits only reads")
        read_only = self.read_only or self._frozen
        if read_only and write:
            raise ChironError("FROZEN", "Writes to this database are disabled during freeze")
        if self.existing_only and not self.path.is_file():
            raise ChironError("DB_UNAVAILABLE", "The prepared database is missing")
        if (read_only or self.existing_only) and self.path.is_symlink():
            raise ChironError("DB_FILE", "Database path must be a regular file")
        use_uri = read_only or self.existing_only
        path = self.path
        if use_uri:
            path = self.path.resolve().as_uri() + ("?mode=rw" if write else "?mode=ro")
        deadline = request_deadline() if self.read_only or self.existing_only else None
        timeout = 5 if deadline is None else min(5, max(0, deadline - time.monotonic()))
        with closing(
            sqlite3.connect(path, timeout=timeout, isolation_level=None, uri=use_uri)
        ) as connection:
            connection.row_factory = sqlite3.Row
            if deadline is not None:
                connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
            connection.execute("PRAGMA foreign_keys = ON")
            if self.kind in {"private", "remote_grants"}:
                connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            with connection:
                yield connection
                if write and deadline is not None and time.monotonic() >= deadline:
                    raise ChironError("REQUEST_TIMEOUT", "Timed out before committing the request")
                if write and self._frozen:
                    raise ChironError(
                        "FROZEN", "Writes to this database are disabled during freeze"
                    )
