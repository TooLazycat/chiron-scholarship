"""Replay the shipped public observations into CHIRON for offline search."""

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from benchmarks.fieldwork.verify import audit, load  # noqa: E402
from chiron.core import (  # noqa: E402
    ChironError,
    Evidence,
    EvidenceStatus,
    Health,
    Record,
    Scan,
    Source,
    digest,
)
from chiron.directory import UniversityDirectory  # noqa: E402
from chiron.opportunities import OpportunityStore  # noqa: E402


def _legacy_observations() -> tuple[list[Source], list[tuple[str, Scan]]]:
    configs = json.loads((ROOT / "configs/legacy_sources.json").read_text(encoding="utf-8"))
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


def replay(data_dir: Path, *, include_legacy: bool = False) -> dict:
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise ChironError("FROZEN", "Snapshot replay is disabled during freeze")
    audit()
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
    directory.import_catalog(ROOT / "configs/universities.csv")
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument(
        "--include-legacy", action="store_true", help="Also replay the 106 public baseline notices"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            replay(args.data_dir, include_legacy=args.include_legacy), ensure_ascii=False, indent=2
        )
    )
