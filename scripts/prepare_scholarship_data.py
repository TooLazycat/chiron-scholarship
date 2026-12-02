#!/usr/bin/env python3
"""Inspect candidate CSVs and ingest vetted public scholarship observations."""

import argparse
import csv
import io
import json
import re
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from chiron.core import (  # noqa: E402
    Evidence,
    EvidenceStatus,
    Health,
    Record,
    Scan,
    Source,
    canonical_url,
    digest,
    json_text,
    public_url,
)
from chiron.financial_opportunities import SCHOLARSHIP_CATEGORIES  # noqa: E402
from chiron.service import Chiron  # noqa: E402

OBSERVATIONS = ROOT / "benchmarks" / "scholarship" / "official-observations.json"
DEVELOPMENT = OBSERVATIONS.with_name("development-observations.rc3.json")
REPRESENTATIONS = {
    "inha_mcp_detail": "mcp_notice_content_utf8",
    "official_web_detail": "retrieved_display_lines_utf8_v1",
}
WINDOWS = {"closed", "within_published_window", "upcoming", "needs_verification"}
FIELDS = {
    "starts_at",
    "deadline_at",
    "eligibility",
    "support_amount",
    "support_purpose",
    "application_method",
    "documents",
    "opportunity_status",
    "published_at",
    "hourly_wage",
    "work_hours",
    "payment_date",
    "headcount",
    "overlap_policy",
    "document_deadline",
}


def catalog_candidates(path, *, limit):
    if path.stat().st_size > 12_000_000:
        raise ValueError("Catalog is larger than the allowed file size")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
        encoding = "utf-8-sig"
    except UnicodeDecodeError:
        text = raw.decode("cp949")
        encoding = "cp949"
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not {"운영기관명", "상품명", "상품구분"}.issubset(reader.fieldnames or ()):
        raise ValueError("File does not expose the expected public catalog columns")
    candidates, total = [], 0
    for row in reader:
        total += 1
        if row.get("상품명") and len(candidates) < limit:
            candidates.append(
                {
                    "provider": row["운영기관명"],
                    "name": row["상품명"],
                    "type": row["상품구분"],
                    "publisher_url_hint": row.get("홈페이지 주소"),
                    "status": "UNVERIFIED",
                    "method": "public_catalog_candidate",
                }
            )
    return {
        "sha256": digest(raw),
        "rows_read": total,
        "encoding": encoding,
        "file_headers": reader.fieldnames,
        "candidates": candidates,
        "database_writes": 0,
    }


def validate_observations(data):
    version = data.get("schema_version")
    if version not in (1, 2) or (version == 2 and data.get("partition") != "development"):
        raise ValueError("Unknown observation version or partition")
    urls, ids = set(), set()
    for item in data["notices"]:
        url = canonical_url(public_url(item["url"], https_only=True))
        if item["id"] in ids or url in urls:
            raise ValueError("Duplicate notice ID or official URL")
        urls.add(url)
        ids.add(item["id"])
        if version == 2:
            proof = item["provenance"]
            if (
                proof["method"] not in REPRESENTATIONS
                or proof["representation"] != REPRESENTATIONS[proof["method"]]
                or not re.fullmatch(r"[a-f0-9]{64}", proof["source_text_sha256"])
                or item["window_at_review"] not in WINDOWS
                or not item["program_key"].strip()
            ):
                raise ValueError("Invalid development observation provenance")


def overlap_report(inventory, notices):
    """Compare only public references. The custodian keeps decisions and labels separately."""
    columns = {"id", "url", "title", "program_key", "source_text_sha256", "representation"}
    if not isinstance(inventory, list) or any(
        not isinstance(row, dict)
        or row.keys() - columns
        or not {"id", "url", "title"} <= row.keys()
        for row in inventory
    ):
        raise ValueError("Supply a public inventory array with id, url and title only or metadata")

    def title_key(value):
        return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())

    matches = []
    for row in inventory:
        url, title = canonical_url(row["url"]), title_key(row["title"])
        for notice in notices:
            reasons = []
            if url == canonical_url(notice["url"]):
                reasons.append("official_url")
            if row["id"] == notice["id"]:
                reasons.append("id")
            if row.get("program_key") and row["program_key"] == notice.get("program_key"):
                reasons.append("program_key")
            proof = notice.get("provenance", {})
            if row.get("source_text_sha256") and (
                row["source_text_sha256"] == proof.get("source_text_sha256")
                and row.get("representation") == proof.get("representation")
            ):
                reasons.append("source_text_sha256")
            if title and SequenceMatcher(None, title, title_key(notice["title"])).ratio() >= 0.85:
                reasons.append("similar_title_review")
            if reasons:
                matches.append(
                    {"inventory_id": row["id"], "development_id": notice["id"], "reasons": reasons}
                )
    return {"inventory_rows": len(inventory), "development_rows": len(notices), "matches": matches}


def import_official(data_dir, data):
    validate_observations(data)
    observed = data["observed_at"]
    scans = []
    for item in data["notices"]:
        category = item["category"]
        if category not in SCHOLARSHIP_CATEGORIES or item["fields"].keys() - FIELDS:
            raise ValueError("Invalid official observation category or fields")
        host = urlsplit(item["url"]).hostname
        source = Source(
            "official-support:" + host,
            item["publisher"],
            "external",
            f"https://{host}/",
            "official-excerpt",
            official=True,
        )
        proof = item.get("provenance")
        if proof:
            method = "reviewed-" + proof["method"].replace("_", "-")
            fingerprint = proof["source_text_sha256"]
            stages = {
                **proof,
                "source_record_id": item["id"],
                "publisher": item["publisher"],
                "window_at_review": item["window_at_review"],
                "scope_note": item.get("scope_note"),
                "native_https": False,
            }
        else:
            method = "reviewed-official-excerpt"
            fingerprint = digest(
                json_text({key: value["quote"] for key, value in item["fields"].items()})
            )
            stages = None
        evidence = {
            key: Evidence(
                value["value"],
                item["url"],
                value["locator"],
                method,
                EvidenceStatus.PARTIAL if key == "eligibility" else EvidenceStatus.VERIFIED,
                value.get("precision"),
                quote=value["quote"],
                content_sha256=fingerprint,
            )
            for key, value in item["fields"].items()
        }
        record = Record(item["id"], item["url"], item["title"], (category,), item["url"], evidence)
        scans.append(
            Scan(
                source,
                Health.PARTIAL,
                observed,
                (record,),
                window="reviewed official excerpt",
                pages_scanned=1,
                items_seen=1,
                listing_parsed=False,
                details_checked=1,
                mode="live_snapshot",
                stages=stages,
            )
        )
    return {
        "method": "reviewed_development_observations"
        if data["schema_version"] == 2
        else "reviewed_official_web_excerpt",
        "native_https": False,
        "records": len(scans),
        "scans": Chiron(data_dir).public.apply(scans),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    catalog = commands.add_parser("catalog")
    catalog.add_argument("csv", type=Path)
    catalog.add_argument("--limit", type=int, choices=range(1, 101), default=10)
    official = commands.add_parser("official")
    official.add_argument("--data-dir", type=Path, required=True)
    official.add_argument(
        "--development",
        action="store_true",
        help="Import the additional rc3 development observations",
    )
    overlap = commands.add_parser(
        "overlap", help="Compare a public metadata inventory on the custodian's machine"
    )
    overlap.add_argument("inventory", type=Path)
    options = parser.parse_args()
    if options.command == "catalog":
        result = catalog_candidates(options.csv, limit=options.limit)
    elif options.command == "overlap":
        inventory = json.loads(options.inventory.read_text(encoding="utf-8"))
        notices = [
            item
            for path in (OBSERVATIONS, DEVELOPMENT)
            for item in json.loads(path.read_text(encoding="utf-8"))["notices"]
        ]
        result = overlap_report(inventory, notices)
    else:
        source = DEVELOPMENT if options.development else OBSERVATIONS
        result = import_official(options.data_dir, json.loads(source.read_text(encoding="utf-8")))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
