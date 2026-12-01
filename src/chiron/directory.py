"""The institutional candidate directory is separate from validated collection sources."""

import json
import sysconfig
from pathlib import Path
from urllib.parse import urlsplit

from .collectors.discovery import discover_boards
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
        identity = canonical_url(url)
        if discovery.get("source_id") != candidate["id"]:
            raise ChironError("SOURCE_MISMATCH", "Discovery report belongs to another school")
        choice = next(
            (item for item in discovery["candidates"] if canonical_url(item["url"]) == identity),
            None,
        )
        home = UniversityDirectory.homepage(candidate)
        if choice is None or not home.owns(identity):
            raise ChironError(
                "BOARD_UNCONFIRMED", "Board was not discovered on the registered official host"
            )
        return Source(
            f"{candidate['id']}-{digest(identity)[:12]}",
            f"{candidate['name']} {choice['label']}",
            "university",
            identity,
            "collection-engine",
            candidate["id"],
            True,
        )
