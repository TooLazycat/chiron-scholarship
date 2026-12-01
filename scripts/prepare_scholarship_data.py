#!/usr/bin/env python3
"""Inspect candidate CSVs and ingest vetted public scholarship observations."""

import argparse
import csv
import io
import json
import sys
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
    digest,
    json_text,
)
from chiron.financial_opportunities import SCHOLARSHIP_CATEGORIES  # noqa: E402
from chiron.service import Chiron  # noqa: E402

OBSERVATIONS = ROOT / "benchmarks" / "scholarship" / "official-observations.json"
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


def import_official(data_dir, data):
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
        fingerprint = digest(
            json_text({key: value["quote"] for key, value in item["fields"].items()})
        )
        evidence = {
            key: Evidence(
                value["value"],
                item["url"],
                value["locator"],
                "reviewed-official-excerpt",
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
            )
        )
    return {
        "method": "reviewed_official_web_excerpt",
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
    options = parser.parse_args()
    if options.command == "catalog":
        result = catalog_candidates(options.csv, limit=options.limit)
    else:
        result = import_official(
            options.data_dir, json.loads(OBSERVATIONS.read_text(encoding="utf-8"))
        )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
