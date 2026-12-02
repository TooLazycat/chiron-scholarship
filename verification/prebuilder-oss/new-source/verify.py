"""Replay separately obtained, hash-checked foundation HTML in fresh temporary databases."""

import argparse
import hashlib
import inspect
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from chiron.cli import execute, parser
from chiron.collection_admin import Capture
from chiron.collectors.discovery import auto_develop
from chiron.collectors.extraction import extract_detail
from chiron.collectors.factory import Rule, _record
from chiron.collectors.network import PublicHTTPS
from chiron.core import ChironError, Source, canonical_url
from chiron.service import Chiron


def replay(site, folder, db, direct, export_index):
    pages = {}
    for row in site["pages"]:
        data = (folder / row["file"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"Capture hash changed for {row['url']}")
        pages[row["url"]] = data.decode()
    bundle = db / "snapshot.json"
    bundle.write_text(json.dumps({"pages": pages}), encoding="utf-8")
    public = Chiron(db).public
    assert public.coverage()["registered_sources"] == 0
    seed = Source(
        site["id"], site["name"], "external", site["homepage"], "directory", official=True
    )
    public.register([seed])
    reader = Capture.get
    reads = []

    def observe(self, url):
        reads.append(url)
        return reader(self, url)

    def cli(*args):
        with patch.object(Capture, "get", observe):
            return execute(parser().parse_args(["--data-dir", str(db), *args]))

    mode = ["--bundle", str(bundle), "--from-live-capture"]
    pinned = ["--board-url", site["board"]] if site["id"] == "hyupsung" else []
    onboard = cli(
        "source-onboard",
        seed.id,
        "--homepage",
        seed.listing_url,
        "--discovery-pages",
        "1",
        "--activate",
        *mode,
        *pinned,
    )
    result = {
        "empty_registry_at_start": True,
        "seed": seed.listing_url,
        "application_transport_requests": 0,
        "onboard_logical_reads": len(reads),
        "board_pinned_by_operator": bool(pinned),
        "candidate_attempts": onboard["candidate_attempts"],
        "validated": onboard["validated"],
        "failure_code": onboard.get("failure_code"),
    }
    if direct:
        client = PublicHTTPS(
            frozenset({urlsplit(seed.listing_url).hostname}), seconds=12, requests=2
        )
        try:
            page = client.get(seed.listing_url)
            transport = {
                "retrieved": True,
                "page_sha256": hashlib.sha256(page.html.encode()).hexdigest(),
            }
        except ChironError as exc:
            transport = {
                "retrieved": False,
                "code": exc.code,
                "cause": getattr(exc.__cause__, "code", None),
            }
        result["separate_direct_homepage"] = {
            **transport,
            "request_budget_used_including_dns_failure": client.request_limit - client.remaining,
        }
    if not onboard["active"]:
        # The publisher exposes two copies of its board: a page wrapper and a linked inner board.
        # Probe the independently retrieved inner pages without publishing a board rule.
        inner = site["pages"][2]["url"]
        next_page = site["pages"][-1]["url"]
        unregistered = Source(
            "inner-probe", site["name"], "external", inner, "collection-engine", official=True
        )
        try:
            attempt = auto_develop(
                public, unregistered, Capture(pages), holdout_url=next_page, frozen=True
            )
            result["operator_inner_pages"] = {"validated": attempt["validated"]}
        except ChironError as exc:
            result["operator_inner_pages"] = {
                "validated": False,
                "code": exc.code,
                "cause": getattr(exc.__cause__, "code", None),
            }
        result["persisted_records"] = len(public.search()["items"])
        return result

    winner = next(attempt for attempt in onboard["attempts"] if attempt["passed"])
    board = public.source(onboard["source_id"])
    result["second_page"] = {
        k: winner[k]
        for k in ("expected", "returned", "precision_hits", "novel_holdout_rows", "labels_sha256")
    }
    reads.clear()
    collected = cli("board-collect", board.id, "--pages", "2", "--details", "4", *mode)
    diagnostics = collected["diagnostics"]
    result["collection"] = {
        k: diagnostics[k]
        for k in (
            "pages_parsed",
            "listing_pages",
            "unique_records",
            "details_parsed",
            "details_attempted",
            "field_states",
            "requests",
            "request_count_kind",
            "failures",
            "end_reason",
        )
    }
    result["collection"]["status"] = collected["scans"][0]["status"]
    assert len(reads) == diagnostics["requests"]
    records = public.search(source_id=board.id)["items"]
    result["persisted_records"] = len(records)
    if export_index:
        labels = {canonical_url(item["url"]): item for item in site["labels"]}
        index = []
        for item in sorted(records, key=lambda r: r["canonical_url"]):
            url = item["canonical_url"]
            entry = {"id": item["id"], "url": url}
            if url in labels:
                entry["title"] = item["title"]
                entry["publisher_display_date"] = labels[url]["published"]
            index.append(entry)
        receipt = {
            "source": board.listing_url,
            "observed_kst": site["observed_kst"],
            "records": index,
        }
        export_index.write_text(
            json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    # The natural collection order selected the four manually labelled details. Swap all ordered
    # pairs, leaving the expected URL unchanged, to expose acceptance of neighbouring headlines.
    rule = Rule(**winner["rule"]["rule"])
    details = site["labels"]
    result["labelled"] = []
    swaps = 0
    for item in details:
        url, title = item["url"], item["title"]
        listed = next(
            (r for r in records if canonical_url(r["canonical_url"]) == canonical_url(url)), None
        )
        expected = _record(board, rule, url, title)
        actual = extract_detail(expected, pages[url], source=board, page_url=url)
        result["labelled"].append(
            {
                "url": url,
                "listing_title_and_url_match": bool(listed and listed["title"] == title),
                "source_detail_identity": actual.identity_confirmed,
                "document_sha256_matches_input": bool(
                    actual.document
                    and actual.document.content_sha256
                    == hashlib.sha256(pages[url].encode()).hexdigest()
                ),
                "warnings": list(actual.warnings),
            }
        )
        for other in details:
            if other["url"] != url:
                wrong = extract_detail(expected, pages[other["url"]], source=board, page_url=url)
                swaps += int(wrong.identity_confirmed)
    result["swapped_detail_identity"] = {
        "accepted": swaps,
        "total": len(details) * (len(details) - 1),
    }
    return result


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("captures", type=Path)
    args.add_argument(
        "--direct",
        action="store_true",
        help="Probe each official homepage with CHIRON's HTTPS client.",
    )
    args.add_argument(
        "--export-index", type=Path, help="Write public record identifiers and reviewed titles."
    )
    options = args.parse_args()
    manifest = Path(__file__).with_name("sites.json")
    report = {"manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(), "sites": {}}
    report["product_files_sha256"] = {
        name: hashlib.sha256(Path(inspect.getfile(obj)).read_bytes()).hexdigest()
        for name, obj in [
            ("M01_M03_discovery", auto_develop),
            ("M03_listing", _record),
            ("M03_detail", extract_detail),
            ("cli", execute),
        ]
    }
    for site in json.loads(manifest.read_text(encoding="utf-8")):
        with TemporaryDirectory(prefix="chiron-field-replay-") as db:
            report["sites"][site["id"]] = replay(
                site, options.captures, Path(db), options.direct, options.export_index
            )
    print(json.dumps(report, indent=2, ensure_ascii=False))
