"""The institutional candidate directory is separate from validated collection sources."""

import json
import sysconfig
from pathlib import Path
from urllib.parse import urlsplit

from .collectors.discovery import discover_boards
from .collectors.factory import board_hosts
from .collectors.network import validate_destination
from .collectors.university import candidates
from .core import ChironError, Source, canonical_url, digest, identifier, json_text, public_url

PUBLIC_REFRESH_BOARD = Source(
    "snu-sees-notices",
    "서울대학교 지구환경과학부 공지",
    "university",
    "https://sees.snu.ac.kr/community/notice?page=0",
    "board-rule",
    "snu",
    True,
)


def config_path(name: str) -> Path:
    for root in (
        Path(__file__).resolve().parents[2],
        Path(sysconfig.get_path("data")) / "share/project-chiron",
    ):
        path = root / "configs" / name
        if path.is_file():
            return path
    raise ChironError("NOT_FOUND", "Bundled configuration file is missing")


class UniversityDirectory:
    def __init__(self, store):
        self.store = store

    def import_catalog(self, path: Path, *, encoding: str = "utf-8-sig") -> dict:
        batch = candidates(path, encoding=encoding)
        with self.store.db.transaction(write=True) as connection:
            for candidate in batch["candidates"]:
                connection.execute(
                    "INSERT INTO university_candidates VALUES (?,?,?) ON CONFLICT(id) DO UPDATE "
                    "SET name=excluded.name,metadata=excluded.metadata",
                    (candidate["id"], candidate["name"], json_text(candidate)),
                )
            total = connection.execute("SELECT count(*) FROM university_candidates").fetchone()[0]
        return {
            "imported": batch["distinct_candidates"],
            "total_candidates": total,
            "missing_homepages": len(batch["unconfirmed_homepages"]),
        }

    def lookup(self, school: str) -> dict:
        with self.store.db.transaction() as connection:
            rows = connection.execute(
                "SELECT metadata FROM university_candidates WHERE id=? OR name=? ORDER BY id LIMIT 2",
                (school, school),
            ).fetchall()
        if not rows:
            raise ChironError(
                "NOT_FOUND", "School missing from the candidate catalog; import the registry first"
            )
        if len(rows) > 1:
            raise ChironError("AMBIGUOUS_SCHOOL", "Select an institution ID for this name")
        return json.loads(rows[0]["metadata"])

    @staticmethod
    def homepage(candidate: dict) -> Source:
        site = urlsplit(public_url(candidate["homepage"]))
        return Source(
            identifier(candidate["id"]),
            candidate["name"],
            "university",
            site._replace(scheme="https").geturl(),
            "directory",
            candidate["id"],
            True,
        )

    def discover(self, candidate: dict, fetcher, *, max_pages: int = 3) -> dict:
        home = self.homepage(candidate)
        return discover_boards(home, home.listing_url, fetcher, max_pages=max_pages)

    @staticmethod
    def board(candidate: dict, discovery: dict, url: str) -> Source:
        return UniversityDirectory.discovered_source(
            UniversityDirectory.homepage(candidate), discovery, url
        )

    @staticmethod
    def registered_homepage(source: Source, homepage: str | None) -> str:
        if not source.enabled or not source.official:
            raise ChironError(
                "SOURCE_DISABLED" if not source.enabled else "SOURCE_UNCONFIRMED",
                "Discovery requires an enabled official source",
            )
        registered = urlsplit(source.listing_url)
        if homepage is None and (
            registered.path not in {"", "/"} or registered.query or registered.fragment
        ):
            raise ChironError("HOMEPAGE_REQUIRED", "Specify the official homepage for this source")
        return validate_destination(homepage or source.listing_url, board_hosts(source))

    @staticmethod
    def discovered_source(home: Source, discovery: dict, url: str) -> Source:
        identity = canonical_url(url)
        if discovery.get("source_id") != home.id:
            raise ChironError("SOURCE_MISMATCH", "Discovery report belongs to another source")
        choice = next(
            (item for item in discovery["candidates"] if canonical_url(item["url"]) == identity),
            None,
        )
        if choice is None or not home.owns(identity):
            raise ChironError(
                "BOARD_UNCONFIRMED", "Board was not discovered on a registered official host"
            )
        board_id = f"{home.id}-{digest(identity)[:12]}"
        if len(board_id) > 128:
            board_id = f"board-{digest(board_id)[:32]}"
        return Source(
            board_id,
            f"{home.name} {choice['label']}"[:160],
            home.kind,
            identity,
            "collection-engine",
            home.institution_id,
            True,
        )

    def admit(self, home, board, attempt, *, registered, activate):
        """Commit a passing probe only while its catalog/registered seed still matches."""
        if attempt.get("passed") is not True or attempt.get("scope") != board.collection_scope():
            raise ChironError("RULE_UNVALIDATED", "Passing validation is required for this board")
        store = self.store
        version = attempt["version"]
        with store.db.transaction(write=True) as connection:
            if registered:
                seed = connection.execute(
                    "SELECT config FROM sources WHERE id=?", (home.id,)
                ).fetchone()
                current = Source(**json.loads(seed[0])) if seed else None
            else:
                seed = connection.execute(
                    "SELECT metadata FROM university_candidates WHERE id=?", (home.id,)
                ).fetchone()
                current = self.homepage(json.loads(seed[0])) if seed else None
            if home != current:
                raise ChironError("VERSION_CONFLICT", "Discovery source changed during validation")
            store.register_missing_in_transaction(connection, [board])
            row = connection.execute(
                "SELECT config FROM sources WHERE id=?", (board.id,)
            ).fetchone()
            existing = Source(**json.loads(row[0]))
            if not existing.enabled or store._source_scope(board) != store._source_scope(existing):
                raise ChironError("RULE_SCOPE_CHANGED", "Existing board settings require review")
            if activate:
                active = connection.execute(
                    "SELECT version FROM active_rules WHERE source_id=?", (board.id,)
                ).fetchone()
                if active and active[0] != version:
                    raise ChironError(
                        "VERSION_CONFLICT", "An active rule already governs this board"
                    )
            report = {k: v for k, v in attempt.items() if k not in {"version", "rule"}}
            store._save_rule(connection, existing, version, attempt["rule"], report, None)
            if activate:
                store._switch_rule_in_transaction(connection, board.id, version)
