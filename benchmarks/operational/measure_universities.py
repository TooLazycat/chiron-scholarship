"""One native HTTPS attempt per pre-registered university, or offline replay of that same capture."""

import argparse
import json
import sys
import tempfile
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import UTC, datetime
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCK = HERE / "university_holdout.json"
LOCK_SHA = "a16016ed4b073b35278e47a2b04b6c0ca4d7092362050fb27c2598fc461ddba2"
sys.path.insert(0, str(ROOT / "src"))
from chiron.collectors.discovery import (  # noqa: E402
    auto_develop,
    discover_boards,
    independent_labels,
)
from chiron.collectors.network import Page, PublicHTTPS  # noqa: E402
from chiron.collectors.runtime import run_collection  # noqa: E402
from chiron.core import ChironError, Source, canonical_url  # noqa: E402
from chiron.opportunities import OpportunityStore  # noqa: E402


def sha(value):
    return sha256(value).hexdigest()


def title_key(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


class PrimaryTitles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pending = None
        self.chunks = []
        self.titles = []
        self.stack = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        parent_hidden, parent_primary = self.stack[-1][1:] if self.stack else (False, False)
        primary = parent_primary or tag in {"article", "main"} or attrs.get("role") == "main"
        jsonld = (
            tag == "script"
            and (attrs.get("type") or "").casefold().partition(";")[0].strip()
            == "application/ld+json"
        )
        style = (attrs.get("style") or "").replace(" ", "").casefold()
        hidden = parent_hidden or (
            tag in {"nav", "aside", "footer", "template", "style", "noscript"}
            or (tag == "header" and not primary)
            or (tag == "script" and not jsonld)
            or "hidden" in attrs
            or "inert" in attrs
            or attrs.get("aria-hidden") == "true"
            or "display:none" in style
            or "visibility:hidden" in style
        )
        if tag not in {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }:
            self.stack.append((tag, hidden, primary))
        if hidden:
            return
        if tag == "h1" or (primary and tag in {"h2", "h3"}):
            self.pending = tag
            self.chunks = []
        elif jsonld:
            self.pending = "jsonld"
            self.chunks = []

    def handle_data(self, data):
        if self.pending and self.stack and not self.stack[-1][1]:
            self.chunks.append(data)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if self.pending != tag and not (self.pending == "jsonld" and tag == "script"):
            return
        text = "".join(self.chunks).strip()
        if self.pending == "jsonld":
            try:
                obj = json.loads(text)
            except (ValueError, RecursionError):
                obj = []
            nodes = (
                obj
                if isinstance(obj, list)
                else obj.get("@graph", [obj])
                if isinstance(obj, dict)
                else []
            )
            if isinstance(nodes, list):
                for node in nodes:
                    if not isinstance(node, dict):
                        continue
                    types = node.get("@type", [])
                    types = [types] if isinstance(types, str) else types
                    if (
                        isinstance(types, list)
                        and any(t in ("Article", "NewsArticle", "BlogPosting") for t in types)
                        and isinstance(node.get("headline"), str)
                    ):
                        self.titles.append(("structured_article", node["headline"]))
        elif text:
            self.titles.append((self.pending, text))
        self.pending = None
        self.chunks = []


class Capture:
    def __init__(self, services, prior=None):
        self.live = services
        self.pages = {}
        self.errors = {}
        self.current = []
        self.maps = {}
        if prior is not None:
            self.errors = prior["errors"]
            self.maps = prior["sitemaps"]
            for key, row in prior["pages"].items():
                self.pages[key] = Page(**row["page"])
                assert sha(self.pages[key].html.encode()) == row["decoded_sha256"]

    def get(self, url):
        self.current.append(url)
        if url in self.pages:
            return self.pages[url]
        if url in self.errors:
            raise ChironError(self.errors[url]["code"], "Captured public request failure")
        if self.live is None:
            raise ChironError("NO_CAPTURE", "URL not observed in the fixed attempt")
        try:
            page = self.live.get(url)
        except ChironError as e:
            cause = getattr(e.__cause__, "code", None)
            self.errors[url] = {"code": e.code, **({"cause": cause} if cause else {})}
            raise
        self.pages[url] = page
        self.pages.setdefault(page.url, page)
        return page

    def sitemaps_for(self, url):
        if self.live is not None and url not in self.maps:
            self.maps[url] = list(self.live.sitemaps_for(url))
        return self.maps.get(url, [])

    def export(self):
        return {
            "pages": {
                k: {"page": asdict(p), "decoded_sha256": sha(p.html.encode())}
                for k, p in self.pages.items()
            },
            "errors": self.errors,
            "sitemaps": self.maps,
        }


def saved_failure(row):
    """Rebuild an error-only trace from the published report, checking its original digest."""
    if row["captures"]:
        raise ValueError(
            "This institution has decoded pages; supply its original capture directory"
        )
    capture = {
        "pages": {},
        "errors": {
            failure["url"]: {key: value for key, value in failure.items() if key != "url"}
            for failure in row["failures"]
        },
        "sitemaps": {},
        "started_at": row["started_at"],
        "transport_requests": row["transport_requests"],
    }
    fingerprint = sha(json.dumps(capture, ensure_ascii=False).encode())
    if fingerprint != row["capture_file_sha256"]:
        raise ValueError("Metadata does not reproduce the complete frozen failure trace")
    return capture, fingerprint


def one(
    item,
    folder,
    live,
    saved=None,
    *,
    inspect_scan=None,
    inspect_listings=None,
    retain_capture=True,
    observe_transport=False,
):
    at = datetime.now(UTC).isoformat()
    start = monotonic()
    url = item["homepage"]
    host = urlsplit(url).hostname
    hosts = frozenset(
        (host, host.removeprefix("www.")) if host.startswith("www.") else (host, "www." + host)
    )
    school_id = item["rank_sha256"][:16]
    file = folder / (school_id + ".json")
    prior = None
    capture_digest = None
    if saved is not None:
        prior, capture_digest = saved_failure(saved[item["name"]])
    elif not live:
        prior = json.loads(file.read_text(encoding="utf-8"))
    source = Source(
        "panel-" + school_id,
        item["name"],
        "university",
        url,
        "panel",
        school_id,
        True,
        approved_hosts=tuple(sorted(hosts)),
    )
    if observe_transport and live:
        from scripts.verify_environment import ObservedHTTPS, transport_stages

        transport = ObservedHTTPS(source, seconds=45, requests=10)
    else:
        transport = PublicHTTPS(hosts, seconds=45, requests=10) if live else None
    cache = Capture(transport, prior)
    row = {
        "university": item["name"],
        "homepage": url,
        "started_at": at if live else prior["started_at"],
        "homepage_decoded": False,
        "board_candidate": None,
        "validated_rule": False,
        "usable_collector": False,
        "followup_reached": False,
        "detail_titles_matched": 0,
        "status": "UNMEASURED",
        "captures": [],
        "failures": [],
        "optional_fields": {
            "independent_gold": 0,
            "deadline_accuracy": None,
            "eligibility_accuracy": None,
        },
        "scope": "one public board per institution",
    }
    stage = "homepage"
    try:
        discovery = discover_boards(source, url, cache, max_pages=3, max_depth=2)
        row["homepage_decoded"] = canonical_url(url) in cache.pages
        row["discovery_failures"] = discovery["failures"]
        row["candidates_observed"] = len(discovery["candidates"])
        if not discovery["candidates"]:
            failure = next(iter(discovery["failures"]), None)
            raise ChironError(
                failure["code"] if failure else "NO_PUBLISHED_CANDIDATE",
                "No eligible board candidate was observed",
            )
        board = discovery["candidates"][0]["url"]
        row["board_candidate"] = board
        source = replace(source, listing_url=board)
        stage = "two_listing_pages"
        with tempfile.TemporaryDirectory(prefix="chiron-holdout-") as tmp:
            report = auto_develop(
                OpportunityStore(Path(tmp)),
                source,
                cache,
                mode="live" if live else "live_snapshot",
                frozen=True,
            )
        row.update(training_url=report["training_url"], holdout_url=report["holdout_url"])
        row["label_basis"] = report["label_basis"]
        row["rule_attempts"] = [
            {
                key: a[key]
                for key in (
                    "passed",
                    "code",
                    "precision_hits",
                    "returned",
                    "expected",
                    "novel_holdout_rows",
                )
                if key in a
            }
            for a in report["attempts"]
        ]
        winner = next(
            (a for a in report["attempts"] if a["passed"] and a.get("novel_holdout_rows", 0) >= 2),
            None,
        )
        if winner is None:
            raise ChironError("RULE_UNVERIFIED", "No rule meeting the registered threshold")
        row["validated_rule"] = True
        training, holdout = (cache.pages[report[k]] for k in ("training_url", "holdout_url"))
        stage = "independent_labels"
        train = independent_labels(training, hosts)
        labels = independent_labels(holdout, hosts)
        train_ids = {canonical_url(k) for k in train}
        targets = {
            url: title for url, title in labels.items() if canonical_url(url) not in train_ids
        }
        if len(targets) < 2:
            raise ChironError(
                "INSUFFICIENT_NOVEL_DETAILS", "Unresolved independent novel detail rows"
            )
        keys = list(targets)[:2]
        selected = {canonical_url(k) for k in keys}
        stage = "pagination_and_detail"
        cache.current.clear()
        scan, _ = run_collection(
            source,
            winner["rule"],
            cache,
            max_pages=2,
            max_details=2,
            mode="live" if live else "live_snapshot",
            retries=0,
            max_attachments=0,
            select_details=lambda records, limit: [
                r for r in records if canonical_url(r.url) in selected
            ][:limit],
        )
        row.update(
            scan_status=str(scan.status),
            details_checked=scan.details_checked,
            followup_reached=report["holdout_url"] in cache.current,
            engine_failure_code=scan.failure_code,
        )
        row["detail_observations"] = []
        for key in keys:
            page = cache.pages.get(key)
            basis = None
            if page is not None:
                parser = PrimaryTitles()
                parser.feed(page.html)
                parser.close()
                basis = next(
                    (
                        kind
                        for kind, title in parser.titles
                        if title_key(title) == title_key(targets[key])
                    ),
                    None,
                )
            row["detail_observations"].append(
                {
                    "url": key,
                    "listed_title_sha256": sha(targets[key].encode()),
                    "primary_title_basis": basis,
                    "decoded": bool(page),
                }
            )
        row["detail_titles_matched"] = sum(
            x["primary_title_basis"] is not None for x in row["detail_observations"]
        )
        if inspect_scan is not None:
            row["readback"] = inspect_scan(scan, selected, cache)
        row["usable_collector"] = (
            row["followup_reached"]
            and scan.details_checked >= 2
            and row["detail_titles_matched"] == 2
        )
        row["status"] = "VERIFIED_IN_CAPTURED_SCOPE" if row["usable_collector"] else "PARTIAL"
    except ChironError as exc:
        row["status"] = "UNVERIFIED"
        row["stopped_at"] = stage
        row["reason"] = exc.code
        if observe_transport and (cause := getattr(exc.__cause__, "code", None)):
            row["reason_cause"] = cause
    if inspect_listings is not None:
        resources = dict.fromkeys(
            [
                canonical_url(url),
                row["board_candidate"],
                row.get("training_url"),
                row.get("holdout_url"),
            ]
        )
        row["published_links"] = inspect_listings(
            [cache.pages[key] for key in resources if key in cache.pages], hosts
        )
    if observe_transport and live:
        row["transport"] = transport_stages(transport.events, transport.decisions)
        row["transport_events"] = transport.events
    if live:
        capture = cache.export() | {
            "started_at": at,
            "transport_requests": 10 - transport.remaining,
        }
        encoded = json.dumps(capture, ensure_ascii=False).encode()
        capture_digest = sha(encoded)
        if retain_capture:
            file.write_bytes(encoded)
    else:
        capture = prior
    row["captures"] = [
        {
            "requested": key,
            "final": p.url,
            "decoded_sha256": sha(p.html.encode()),
            "media_type": p.media_type,
        }
        for key, p in cache.pages.items()
    ]
    row["failures"] = [{"url": k, **v} for k, v in cache.errors.items()]
    row["capture_file_sha256"] = capture_digest or sha(file.read_bytes())
    row["transport_requests"] = capture["transport_requests"] if live else 0
    row["elapsed_ms"] = round((monotonic() - start) * 1000)
    return row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--capture", type=Path)
    action.add_argument("--replay", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path to preserve the audit history")
    assert sha(LOCK.read_bytes()) == LOCK_SHA
    plan = json.loads(LOCK.read_bytes())
    folder = (args.capture or args.replay).resolve()
    live = args.capture is not None
    saved = None
    if live:
        folder.mkdir(mode=0o700, parents=False, exist_ok=False)
    elif folder.is_file():
        metadata = json.loads(folder.read_bytes())
        if (
            metadata.get("panel_sha256") != LOCK_SHA
            or metadata.get("mode") != "native_chiron_https"
        ):
            parser.error("Expected a native report for this pre-registered panel")
        saved = {row["university"]: row for row in metadata["universities"]}
    with ThreadPoolExecutor(max_workers=2) as executor:
        rows = list(
            executor.map(lambda item: one(item, folder, live, saved), plan["selection"]["selected"])
        )
    result = {
        "checked_at": datetime.now(UTC).isoformat(),
        "mode": "native_chiron_https" if live else "offline_replay_of_native_attempt",
        "panel_sha256": LOCK_SHA,
        "engine_sha256": {
            f: sha((ROOT / "src/chiron/collectors" / f).read_bytes())
            for f in (
                "factory.py",
                "network.py",
                "runtime.py",
                "formats.py",
                "discovery.py",
                "extraction.py",
            )
        },
        "active_transport_limits": {"requests": 10, "seconds": 45, "concurrent_schools": 2},
        "predeclared_max_requests": 16,
        "source_documentation": "CHIRON native transport enforces its existing lower per-instance ceiling of 10 requests including robots and redirects. Raw public pages, when available, stay only in the supplied scratch capture directory.",
        "nominated": len(rows),
        "homepage_decoded": sum(r["homepage_decoded"] for r in rows),
        "board_candidates": sum(bool(r["board_candidate"]) for r in rows),
        "validated_rules": sum(r["validated_rule"] for r in rows),
        "paginated": sum(r["followup_reached"] for r in rows),
        "corroborated_two_details": sum(r["detail_titles_matched"] == 2 for r in rows),
        "usable_collectors": sum(r["usable_collector"] for r in rows),
        "transport_requests": sum(r["transport_requests"] for r in rows),
        "reason_counts": dict(Counter(r.get("reason", r["status"]) for r in rows)),
        "universities": rows,
    }
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: v
                for k, v in result.items()
                if k not in {"universities", "engine_sha256", "source_documentation"}
            },
            ensure_ascii=False,
        )
    )
