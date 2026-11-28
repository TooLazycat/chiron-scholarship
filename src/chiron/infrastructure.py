import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .core import ChironError

KINDS = {"public": 1128812593, "private": 1128812594}
MIGRATIONS = Path(__file__).parent / "migrations"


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
    def __init__(self, root: Path, kind: str):
        application_id = KINDS[kind]
        migrations = _migration_files(kind)
        self.kind = kind
        self.path = root / f"{kind}.sqlite3"
        if self.path.is_symlink() or (self.path.exists() and not self.path.is_file()):
            raise ChironError("DB_FILE", "Database path must be a regular file")
        if self.path.is_file():
            with self.transaction() as connection:
                current = connection.execute("PRAGMA user_version").fetchone()[0]
                application = connection.execute("PRAGMA application_id").fetchone()[0]
            # Normal readers can open a current database while a collector owns a write reservation.
            if current == len(migrations) and application == application_id:
                return
        if self._frozen:
            raise ChironError(
                "FROZEN", "A prepared current public database is required during freeze"
            )
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        descriptor = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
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

    @property
    def _frozen(self) -> bool:
        return self.kind == "public" and os.environ.get("CHIRON_FREEZE") == "1"

    @contextmanager
    def transaction(self, *, write: bool = False):
        read_only = self._frozen
        if read_only and write:
            raise ChironError("FROZEN", "Public writes are disabled during freeze")
        path = self.path.resolve().as_uri() + "?mode=ro" if read_only else self.path
        with closing(
            sqlite3.connect(path, timeout=5, isolation_level=None, uri=read_only)
        ) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            if self.kind == "private":
                connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            with connection:
                yield connection
                if write and self._frozen:
                    raise ChironError("FROZEN", "Public writes are disabled during freeze")
