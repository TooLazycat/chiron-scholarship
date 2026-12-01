"""Restore dated public metadata using the same projection in source and wheel installs."""

import hashlib
import json
import os
import sqlite3
import tempfile
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from .core import ChironError, Evidence, EvidenceStatus, Health, Record, Scan, Source, digest
from .directory import UniversityDirectory, config_path
from .infrastructure import KINDS
from .opportunities import OpportunityStore

SAMPLE_IDENTITY = (218, "95d591a202f47514676c342a0904b262b93d08509ffd2d9f228a8010e58a22a8")


def load(name: str) -> dict:
    root = config_path("universities.csv").parent.parent
    return json.loads((root / "benchmarks" / "fieldwork" / name).read_text(encoding="utf-8"))


def _legacy_observations() -> tuple[list[Source], list[tuple[str, Scan]]]:
    configs = json.loads((config_path("legacy_sources.json")).read_text(encoding="utf-8"))
    sources = {row["id"]: Source(**row) for row in (*configs["sources"], load("snu/source.json"))}
    index = load("legacy_public_index.json")
    historical = []
    for row in index["scans"]:
        report = row["coverage"]
        if report["mode"] != "live_snapshot":
            raise ValueError("Historical observations require a recorded public source")
        scan = Scan(
            sources[row["source_id"]],
            records=tuple(Record.load(item) for item in row["records"]),
            **{
                **report,
                "status": Health(report["status"]),
                "warnings": tuple(report["warnings"]),
                "stages": {
                    "observation_method": "legacy_public_metadata_projection",
                    "direct_chiron_https": False,
                },
            },
        )
        historical.append((row["original_scan_id"], scan))
    ids = sorted({r.key for _, scan in historical for r in scan.records})
    if digest("\n".join(ids) + "\n") != index["identity_sha256"]:
        raise ValueError("Historical public notice identities differ from the recorded baseline")
    return list(sources.values()), historical


def replay_observations(data_dir: Path, *, include_legacy: bool = False) -> dict:
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Snapshot replay is disabled during freeze")
    document = load("notices.json")
    by_school = defaultdict(list)
    for item in document["records"]:
        url = item["detail_url"]
        method = "public-web-list-and-detail"
        evidence = {
            "title": Evidence(
                item["title"],
                url,
                "detail heading or standalone title",
                method,
                EvidenceStatus.VERIFIED,
                quote=item["title"],
            ),
            "published_at": Evidence(
                item["listed_on"],
                url,
                "listing and detail publication dates",
                method,
                EvidenceStatus.VERIFIED,
                precision="date",
            ),
        }
        by_school[item["school"]].append(
            Record(digest(url), url, item["title"], ("general",), url, evidence)
        )
    store = OpportunityStore(data_dir)
    directory = UniversityDirectory(store)
    directory.import_catalog(config_path("universities.csv"))
    scans = []
    for board in load("boards.json")["rows"]:
        school = directory.lookup(board["school"])
        records = by_school[board["school"]]
        board_url = board["board_url"]
        allowed = sorted(
            {urlsplit(r.url).hostname for r in records} - {urlsplit(board_url).hostname}
        )
        source = Source(
            "web-observation:" + digest(board_url)[:20],
            board["school"] + " " + board["scope"],
            "university",
            board_url,
            "public-web-snapshot",
            school["id"],
            True,
            approved_hosts=allowed,
        )
        timeout = board["status"] == "WEB_TIMEOUT"
        scans.append(
            Scan(
                source,
                Health.UNVERIFIED if timeout else Health.PARTIAL,
                document["checked_at"],
                tuple(records),
                window="selected published notices visible to the public web reader",
                items_seen=len(records) if records else None,
                listing_parsed=not timeout,
                truncated=True,
                details_checked=len(records),
                failure_code="TIMEOUT" if timeout else None,
                mode="live_snapshot",
                stages={
                    "observation_method": document["method"],
                    "board_status": board["status"],
                    "direct_chiron_https": False,
                    "human_reviewed": document["human_reviewed"],
                },
            )
        )
    sources, historical = _legacy_observations() if include_legacy else ([], [])
    with store.db.transaction(write=True) as connection:
        store.register_missing_in_transaction(connection, sources)
        incoming = list(scans)
        for original_id, scan in historical:
            # Keep the original, richer observation if this DB already contains it.
            if not connection.execute(
                "SELECT 1 FROM scans WHERE id=? AND source_id=?", (original_id, scan.source.id)
            ).fetchone():
                incoming.append(scan)
        for scan in incoming:
            saved = connection.execute(
                "SELECT config FROM sources WHERE id=?", (scan.source.id,)
            ).fetchone()
            if saved and Source(**json.loads(saved[0])) != scan.source:
                raise ChironError(
                    "SOURCE_CONFIG_CHANGED", "Snapshot conflicts with registered source settings"
                )
        store.apply_in_transaction(connection, incoming)
    result = {
        "mode": "live_snapshot",
        "boards": len(scans),
        "boards_with_details": sum(bool(s.records) for s in scans),
        "public_notice_urls": sum(len(s.records) for s in scans),
        "stored_unique_opportunities": store.coverage()["stored_unique_opportunities"],
        "direct_https_requests": 0,
    }
    if include_legacy:
        result["legacy_source_scans"] = len(historical)
        result["legacy_public_notice_urls"] = sum(len(scan.records) for _, scan in historical)
    return result


def apply_reviewed_fields(data_dir: Path) -> int:
    """Attach later field observations to existing snapshot IDs without reading evaluation labels."""
    bundle = load("field_updates_021.json")
    notices = {item["detail_url"]: item for item in load("notices.json")["records"]}
    store = OpportunityStore(data_dir)
    groups = defaultdict(list)
    for row in bundle["records"]:
        item = notices[row["url"]]
        groups["web-observation:" + digest(item["board_url"])[:20]].append(
            Record(
                digest(row["url"]),
                row["url"],
                item["title"],
                ("general",),
                row["url"],
                {
                    name: Evidence(
                        url=row["source_url"],
                        method=bundle["method"],
                        **{**field, "status": EvidenceStatus(field["status"].upper())},
                    )
                    for name, field in row["fields"].items()
                },
            )
        )
    scans = [
        Scan(
            store.source(source_id),
            Health.PARTIAL,
            bundle["observed_at"],
            tuple(records),
            window="retrospective review of selected previously observed notice fields",
            items_seen=len(records),
            listing_parsed=False,
            details_checked=len(records),
            truncated=True,
            mode="live_snapshot",
            stages={
                "observation_method": bundle["method"],
                "direct_chiron_https": False,
                "human_reviewed": False,
            },
        )
        for source_id, records in groups.items()
    ]
    store.apply(scans)
    return len(bundle["records"])


def identity(path: Path) -> tuple[int, str]:
    """Fingerprint every public ID and representative URL, in stable key order."""
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA application_id").fetchone()[0] != KINDS["public"]:
            raise ChironError("DB_FILE", "Expected a CHIRON public database")
        pairs = db.execute("SELECT id, canonical_url FROM opportunities ORDER BY id")
        digest_pairs = hashlib.sha256()
        count = 0
        for notice_id, url in pairs:
            digest_pairs.update(f"{notice_id}\t{url}\n".encode())
            count += 1
        return count, digest_pairs.hexdigest()


def _public_kit() -> bool:
    marker = config_path("site.example.json").with_name("public-sample.json")
    if not marker.is_file():
        return False
    if json.loads(marker.read_bytes()) != {"schema": 1, "sample": "chiron-authored-fixture"}:
        raise ChironError("SAMPLE_MISMATCH", "Unrecognized bundled sample profile")
    return True


_FIXTURE_URL = "https://example.org/chiron/fixture/scholarship"
_FIXTURE_KEY = digest(_FIXTURE_URL)[:32]
_FIXTURE_IDENTITY = (1, digest(f"{_FIXTURE_KEY}\t{_FIXTURE_URL}\n"))


def _seed_public_kit(stage: Path) -> None:
    title = "[합성 예시] 장학금 검색 연습"
    source = Source(
        "fixture:install",
        "CHIRON 합성 설치 예제",
        "external",
        _FIXTURE_URL,
        "fixture",
        enabled=False,
    )
    item = Record(
        "install-scholarship",
        _FIXTURE_URL,
        title,
        ("scholarship",),
        evidence={
            "title": Evidence(
                title,
                _FIXTURE_URL,
                "synthetic title",
                "authored install fixture",
                EvidenceStatus.UNVERIFIED,
            )
        },
    )
    OpportunityStore(stage).apply(
        [
            Scan(
                source,
                Health.UNVERIFIED,
                "2026-12-01T00:00:00+00:00",
                (item,),
                window="Synthetic installer exercise; no publisher was queried",
                mode="fixture",
            )
        ]
    )


def initialize(data_dir: Path) -> dict:
    """Publish a fully checked snapshot once. Never merge into an existing public DB."""
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Snapshot initialization is disabled during freeze")
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = data_dir / "public.sqlite3"
    if target.is_symlink():
        raise ChironError("DB_FILE", "Refusing a symbolic link for the public database")
    synthetic = _public_kit()
    expected = _FIXTURE_IDENTITY if synthetic else SAMPLE_IDENTITY
    created = False
    if not target.exists():
        with tempfile.TemporaryDirectory(prefix=".sample-", dir=data_dir) as stage:
            staged = Path(stage) / target.name
            if synthetic:
                _seed_public_kit(Path(stage))
            else:
                replay_observations(Path(stage), include_legacy=True)
                apply_reviewed_fields(Path(stage))
            if identity(staged) != expected:
                raise ChironError("SAMPLE_MISMATCH", "Public sample identifiers or URLs changed")
            try:
                os.link(staged, target)
                created = True
            except FileExistsError:
                pass
            except OSError as exc:
                raise ChironError(
                    "DATA_FILESYSTEM", "Sample initialization requires local filesystem hard links"
                ) from exc
    if target.is_symlink():
        raise ChironError("DB_FILE", "Refusing a symbolic link for the public database")
    count, checksum = identity(target)
    return {
        "created": created,
        "status": "sample_initialized" if created else "existing_database_preserved",
        "stored_unique_opportunities": count,
        "identity_sha256": checksum,
        "sample_matches": (count, checksum) == expected,
        "sample_mode": ("fixture" if synthetic else "live_snapshot")
        if (count, checksum) == expected
        else "existing_store",
        "direct_https_requests": 0,
    }
