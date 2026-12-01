"""Measure one registered board through the frozen product and its real stdio readback."""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit


def summarize(scan, detail, fetcher, records, readback, transport):
    pages = detail["listing_pages"]
    stages = transport(fetcher.events, fetcher.decisions)
    first = (detail["failures"] or [None])[0]
    first_rows = pages[0]["novel_records"] if pages else None
    novel = bool(
        len(pages) >= 2
        and pages[1]["url_sha256"] != pages[0]["url_sha256"]
        and pages[1]["novel_records"] > 0
    )
    stages["listing"] = {"status": "PASSED" if first_rows else "UNVERIFIED", "rows": first_rows}
    stages["pagination"] = {"status": "PASSED" if novel else "UNVERIFIED", "pages": pages}
    stages["detail"] = {
        "status": "PASSED" if records else "UNVERIFIED",
        "attempted": detail["details_attempted"],
        "verified_ids": [r.key for r in records],
    }
    attachments = {k: detail["attachments_" + k] for k in ("discovered", "attempted", "parsed")}
    if attachments["discovered"]:
        all_parsed = attachments["parsed"] == attachments["attempted"] == attachments["discovered"]
        attachment_status = "PASSED" if all_parsed else "PARTIAL"
    elif len(records) == detail["details_attempted"] > 0:
        # Zero visible links in every checked detail is a valid no-attachment path.
        attachment_status = "NONE_OBSERVED"
    else:
        attachment_status = "NOT_TESTED"
    stages["attachment"] = {"status": attachment_status, **attachments}
    complete_ids = []
    fields = {}
    for record in records:
        observation = {}
        for key in ("deadline_at", "eligibility"):
            ev = record.evidence.get(key)
            observation[key] = {
                "status": str(ev.status) if ev else "NO_VALUE",
                "quote_and_location": bool(ev and ev.quote and ev.locator and ev.content_sha256),
            }
        fields[record.key] = observation
        if all(v["status"] == "VERIFIED" and v["quote_and_location"] for v in observation.values()):
            complete_ids.append(record.key)
    stages["field_extraction"] = {
        "status": "PASSED" if complete_ids else ("PARTIAL" if records else "NOT_TESTED"),
        "fields_by_id": fields,
        "verified_same_record_ids": complete_ids,
    }
    stages["sqlite"] = {
        "status": readback["sqlite"],
        "verified_records": readback["verified_records"],
    }
    stages["mcp_stdio"] = readback["mcp"]
    status = (
        "PASSED"
        if not first
        and all(
            v["status"] == "PASSED" or (k == "attachment" and v["status"] == "NONE_OBSERVED")
            for k, v in stages.items()
        )
        else "PARTIAL"
        if records or first_rows
        else "BLOCKED"
        if first
        and (
            first["code"]
            in {
                "ROBOTS_UNVERIFIED",
                "ROBOTS_DISALLOWED",
                "DNS_ERROR",
                "TLS_ERROR",
                "BLOCKED",
                "RATE_LIMITED",
                "CAPTCHA",
                "LOGIN_REQUIRED",
            }
        )
        else "FAILED"
    )
    return {
        "status": status,
        "mode": "direct_https",
        "cohort": "previously_registered",
        "source_id": scan.source.id,
        "official_board": scan.source.listing_url,
        "observed_at": scan.observed_at,
        "stages": stages,
        "first_failure": first,
        "failures": detail["failures"],
        "transport_events": fetcher.events,
        "requests": fetcher.request_limit - fetcher.remaining,
        "scope": {"boards": 1, "max_pages": 2, "max_details": 3, "max_attachments": 2},
    }


def run(product):
    # The driver supplies a fresh detached product checkout and isolated OS profile.
    sys.path.insert(0, str(product))
    from benchmarks.hardening_022.verify_collection import persist_and_query
    from chiron.collectors.network import PublicHTTPS
    from scripts.verify_environment import (
        ObservedHTTPS,
        Source,
        canonical_url,
        registered_rule,
        run_collection,
        transport_stages,
    )

    path = product / "benchmarks/fieldwork/snu_validated_rule.json"
    source = Source(**json.loads(path.read_bytes())["source"])
    rule = registered_rule(source, path)

    class BoardTrace(ObservedHTTPS):
        def get(self, url):
            # The frozen observer calls all follow-up listings "detail"; use the
            # approved same-board pagination path and its article-ID key here.
            from urllib.parse import parse_qs

            current, listing = urlsplit(url), urlsplit(self.listing_url)
            article_key = rule["config"]["rule"]["query_key"]
            self.stage = (
                "listing"
                if (
                    (current.netloc, current.path) == (listing.netloc, listing.path)
                    and article_key not in parse_qs(current.query)
                )
                else "detail"
            )
            return PublicHTTPS.get(self, url)

    fetcher = BoardTrace(source, seconds=60, requests=10)
    scan, stats = run_collection(
        source,
        rule["config"],
        fetcher,
        mode="live",
        max_pages=2,
        max_details=3,
        max_attachments=2,
        retries=0,
    )
    checked = {canonical_url(url) for url in stats["detail_ok_urls"]}
    records = [r for r in scan.records if canonical_url(r.url) in checked]
    return summarize(
        scan, stats, fetcher, records, persist_and_query(scan, records), transport_stages
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", type=Path, required=True)
    cli = parser.parse_args()
    if os.environ.get("CHIRON_FREEZE") == "1":
        raise SystemExit("Verification frozen")
    print(json.dumps(run(cli.product.resolve(strict=True)), ensure_ascii=False))
