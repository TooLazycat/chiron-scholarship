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


def replay(data_dir: Path) -> dict:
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
    runs = store.apply(scans)
    return {
        "mode": "live_snapshot",
        "boards": len(runs),
        "boards_with_details": sum(bool(s.records) for s in scans),
        "public_notice_urls": sum(len(s.records) for s in scans),
        "stored_unique_opportunities": store.coverage()["stored_unique_opportunities"],
        "direct_https_requests": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    print(json.dumps(replay(parser.parse_args().data_dir), ensure_ascii=False, indent=2))
