import os
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from .core import ChironError

KINDS = {"public": 1128812593, "private": 1128812594}
VERSION = 1


class Database:
    def __init__(self, root: Path, kind: str):
        self.kind = kind
        self.path = root / f"{kind}.sqlite3"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.is_symlink() or (self.path.exists() and not self.path.is_file()):
            raise ChironError("DB_FILE", "Database path must be a regular file")
        descriptor = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(descriptor)
        with self.transaction(write=True) as connection:
            current = connection.execute("PRAGMA user_version").fetchone()[0]
            application = connection.execute("PRAGMA application_id").fetchone()[0]
            if current == VERSION and application == KINDS[kind]:
                return
            tables = connection.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1"
            ).fetchone()
            if current != 0 or application != 0 or tables:
                raise ChironError("SCHEMA_VERSION", "Database or schema version is incompatible")
            script = (Path(__file__).parent / "migrations" / f"{kind}_001.sql").read_text(
                encoding="utf-8"
            )
            for statement in script.split(";"):
                if statement.strip():
                    connection.execute(statement)
            connection.execute(f"PRAGMA application_id = {KINDS[kind]}")
            connection.execute(f"PRAGMA user_version = {VERSION}")

    @contextmanager
    def transaction(self, *, write: bool = False):
        with closing(sqlite3.connect(self.path, timeout=5, isolation_level=None)) as connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            if self.kind == "private":
                connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            with connection:
                yield connection
