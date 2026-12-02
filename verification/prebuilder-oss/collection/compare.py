"""Offline same-input comparison of CHIRON's HTML tokenizer and pinned DOM backends.

Run in an isolated interpreter for each arm. Only contact-free public reconstructions and
synthetic drift are read. Networking/downloading, private DBs and active rules are external
to the comparison. The temporary public store below is discarded after each arm.
"""

import argparse
import base64
import hashlib
import json
import platform
import statistics
import sys
import time
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PINS = {"lxml": "6.2.1", "Scrapy": "2.20.0", "scrapling": "0.5.2", "trafilatura": "2.4.0"}


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def installation(name):
    """Check the runtime distribution against its own recorded contents before import."""
    try:
        dist = metadata.distribution(name)
    except metadata.PackageNotFoundError:
        return {"status": "NOT_INSTALLED", "required": PINS[name]}
    if dist.version != PINS[name]:
        return {"status": "PIN_MISMATCH", "required": PINS[name], "found": dist.version}
    records = []
    size = 0
    for item in sorted(dist.files or []):
        if not item.hash:
            continue
        algorithm = item.hash.mode
        path = item.locate()
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, algorithm)
        actual = base64.urlsafe_b64encode(digest.digest()).rstrip(b"=")
        if actual.decode() != item.hash.value:
            raise ValueError(f"Installed file hash mismatch for {name}")
        records.append((str(item), algorithm, item.hash.value))
        size += path.stat().st_size
    if not records:
        raise ValueError(f"No hashed files for {name}")
    return {
        "status": "LOCALLY_VERIFIED",
        "version": dist.version,
        "recorded_bytes": size,
        "hashed_files": len(records),
        "file_manifest_sha256": fingerprint(json.dumps(records).encode()),
    }


def patch_reader(backend):
    from chiron.collectors import factory

    original = factory.AnchorReader
    if backend == "CHIRON":
        return patch.object(factory, "AnchorReader", original)
    from lxml import etree

    if backend == "lxml":
        from lxml import html

        def dom(body):
            return html.document_fromstring(
                body, parser=html.HTMLParser(no_network=True, huge_tree=False, encoding="utf-8")
            )
    elif backend == "Scrapy":
        from scrapy.http import HtmlResponse

        def dom(body):
            return HtmlResponse(
                "https://campus.example.org/", body=body, encoding="utf-8"
            ).selector.root
    else:
        from scrapling import Selector

        def dom(body):
            # Private DOM handle reviewed against the pinned release; never enable adaptive storage.
            return Selector(body, adaptive=False, huge_tree=False)._root

    class DOMReader(original):
        def feed(self, source):
            tree = dom(source.encode("utf-8"))
            for event, node in etree.iterwalk(tree, events=("start", "end"), tag="*"):
                if event == "start":
                    self.handle_starttag(node.tag, node.attrib.items())
                    if node.text:
                        self.handle_data(node.text)
                else:
                    self.handle_endtag(node.tag)
                    if node.tail:
                        self.handle_data(node.tail)

    return patch.object(factory, "AnchorReader", DOMReader)


def run_cases():
    from chiron.collection_admin import Capture
    from chiron.collectors.discovery import auto_develop
    from chiron.collectors.factory import Rule, discover, parse
    from chiron.collectors.network import Page
    from chiron.collectors.runtime import run_collection
    from chiron.core import Source
    from chiron.engine_demo import LISTING, _bundle
    from chiron.opportunities import OpportunityStore

    folder = ROOT / "benchmarks/fieldwork/snu"
    sample = ROOT / "verification/collection-032/snu-sees/bundle.json"
    data = json.loads(sample.read_bytes())
    meta, pages = data["metadata"], data["pages"]
    hosts = frozenset({"sees.snu.ac.kr"})
    rule = Rule("sees.snu.ac.kr", "/community/notice", query_key="bbsidx")
    labels = json.loads((folder / "labels.json").read_bytes())
    holdout = Page(meta["next_listing"], (folder / "holdout.html").read_text())
    training = Page(meta["listing"], pages[meta["listing"]])
    discovery = discover(Page(meta["source"], pages[meta["source"]]), hosts)
    rows, following = parse(training, rule, hosts)
    got, _ = parse(holdout, rule, hosts)
    official = Source(
        "snu-board", "서울대 공지", "university", meta["listing"], "board-rule", "snu", True
    )
    cfg = {
        "format": "html",
        "rule": {"host": rule.host, "prefix": rule.prefix, "query_key": rule.query_key},
    }
    _, scan = run_collection(
        official, cfg, Capture(pages), max_pages=2, max_details=2, mode="live_snapshot"
    )
    mismatch = dict(pages)
    for url in rows:
        mismatch[url] = "<article><h1>다른 공지</h1><p>2026-11-30</p></article>"
    _, invalid = run_collection(
        official, cfg, Capture(mismatch), max_pages=2, max_details=2, mode="fixture"
    )
    with TemporaryDirectory() as temp:
        store = OpportunityStore(Path(temp))
        src = Source("drift", "합성 대학", "university", LISTING, "board-rule", "test", True)
        first = auto_develop(store, src, _bundle(), mode="fixture")
        store.activate_rule(src.id, next(x["version"] for x in first["attempts"] if x["passed"]))
        before_cfg = store.rule(src.id)["config"]
        _, broken = run_collection(src, before_cfg, _bundle(changed=True), mode="fixture")
        repaired = auto_develop(store, src, _bundle(changed=True), mode="fixture", repair=True)
        winner = next((x for x in repaired["attempts"] if x["passed"]), None)
        after = {}
        if winner:
            store.activate_rule(src.id, winner["version"])
            _, after = run_collection(
                src, store.rule(src.id)["config"], _bundle(changed=True), mode="fixture"
            )
    timings = []
    for _ in range(30):
        started = time.perf_counter_ns()
        parse(holdout, rule, hosts)
        timings.append((time.perf_counter_ns() - started) / 1e6)
    return {
        "public_projection": {
            "discovery_target_found": meta["listing"] in [x["url"] for x in discovery],
            "observed_menu_candidates": len(discovery),
            "distinct_holdout_labels": len(labels),
            "returned_holdout_rows": len(got),
            "correct_holdout_pairs": sum(got.get(url) == title for url, title in labels.items()),
            "correct_next_page": following == meta["next_listing"],
            "detail_identity_checks": scan["details_attempted"],
            "verified_details": scan["details_parsed"],
            "bad_details_tested": invalid["details_attempted"],
            "bad_details_accepted": invalid["details_parsed"],
            "listing_pages": scan["pages_parsed"],
            "unique_records": scan["unique_records"],
            "logical_fetches": scan["requests"],
            "network_requests": 0,
        },
        "synthetic_drift": {
            "before_failure": broken["failure_code"],
            "repair_validated": bool(winner),
            "holdout_matches": winner["precision_hits"] if winner else 0,
            "recollected_unique": after.get("unique_records", 0),
            "parsed_details": after.get("details_parsed", 0),
            "failed_scan_logical_reads": broken["requests"],
            "recollect_logical_reads": after.get("requests", 0),
        },
        "warm_holdout_parse_ms": {
            "trials": len(timings),
            "median": statistics.median(timings),
            "p95": sorted(timings)[28],
        },
        "input_sha256": {
            str(p.relative_to(ROOT)): fingerprint(p.read_bytes())
            for p in (sample, folder / "holdout.html", folder / "labels.json")
        },
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--source-root", required=True, type=Path, help="An exported or checked-out CHIRON tree"
    )
    ap.add_argument("--backend", required=True, choices=("CHIRON", "lxml", "Scrapy", "scrapling"))
    args = ap.parse_args()
    sys.path.insert(0, str(args.source_root.resolve() / "src"))
    info = {
        "backend": args.backend,
        "python": platform.python_version(),
        "platform": platform.platform(),
    }
    if args.backend in PINS:
        info["package"] = installation(args.backend)
        if info["package"]["status"] != "LOCALLY_VERIFIED":
            print(json.dumps(info))
            return
    # Metric excludes distribution-file integrity checking from the warm parse timer.
    with patch_reader(args.backend):
        info.update(run_cases())
    if sys.platform != "win32":
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        info["process_peak_rss_mib"] = rss / (1024**2 if sys.platform == "darwin" else 1024)
    print(json.dumps(info, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
