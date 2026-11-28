"""Two bounded direct HTTPS experiments using the frozen release's collector and field extractor."""

import hashlib
import json
import re
import tempfile
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from measure_universities import LOCK, LOCK_SHA, one

from chiron.collectors.extraction import extract_detail
from chiron.collectors.network import PublicHTTPS, validate_destination
from chiron.core import ChironError, Record, Source, canonical_url, digest

HERE = Path(__file__).resolve().parent


def norm(s):
    return "".join(ch for ch in unicodedata.normalize("NFKC", s).casefold() if ch.isalnum())


class ListingLinks(HTMLParser):
    """Only links a static HTML document actually publishes."""

    def __init__(self):
        super().__init__()
        self.links, self.parts = [], []
        self.href = None

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
            self.parts = []

    def handle_data(self, data):
        if self.href:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            self.links.append((self.href, " ".join(self.parts)))
            self.href = None


def refusal(exc):
    return [exc.code, getattr(exc.__cause__, "code", None)]


def date_match(value, expected):
    if "T" not in expected:
        return value == expected
    try:
        return datetime.fromisoformat(value) == datetime.fromisoformat(expected)
    except (ValueError, TypeError):
        return False


def labelled(row):
    listing, reference = row["listing_url"], row.get("detail_url")
    title = row.get("sample_title")
    hosts = frozenset(urlsplit(x).hostname for x in (listing, reference) if x)
    key = "ref-" + digest(listing)[:12]
    source = Source(
        key,
        row["school"],
        "university",
        listing,
        "html",
        key,
        True,
        approved_hosts=tuple(sorted(hosts)),
    )
    transport = PublicHTTPS(hosts, seconds=35, requests=7)
    report = {
        "school": row["school"],
        "listing_received": False,
        "target_on_list": False,
        "detail_received": False,
        "detail_parsed": False,
        "requests": 0,
    }
    for field in ("deadline", "eligibility"):
        report[field] = {"gold": field in row, "provided": False, "correct": False}
    try:
        page = transport.get(listing)
        report["listing_received"] = True
        reader = ListingLinks()
        reader.feed(page.html)
        for href, text in reader.links:
            try:
                url = validate_destination(urljoin(page.url, href), hosts)
            except (ValueError, ChironError):
                continue
            same_url = reference and canonical_url(url) == canonical_url(reference)
            same_title = title and norm(text) == norm(title)
            if same_url or same_title:
                report["target_on_list"] = True
                if not reference:
                    reference = url
                if not title and same_url:
                    title = text.strip()
                break
    except ChironError as exc:
        report["list_failure"] = refusal(exc)
    if reference:
        try:
            page = transport.get(reference)
            report["detail_received"] = True
            report["detail_sha256"] = digest(page.html.encode())
            if title:
                record = Record(digest(reference), reference, title, ("general",), reference)
                result = extract_detail(
                    record,
                    page.html,
                    source=source,
                    page_url=page.url,
                    content_type=page.media_type,
                )
                report["detail_parsed"] = result.parsed and result.identity_confirmed
                report["detail_diagnostics"] = [
                    x for x in result.warnings if re.fullmatch(r"[A-Z0-9_]+", x)
                ]
                if report["detail_parsed"]:
                    for field, prop in (
                        ("deadline", "deadline_at"),
                        ("eligibility", "eligibility"),
                    ):
                        ev = result.record.evidence.get(prop)
                        if ev is None:
                            continue
                        receipt = report[field]
                        receipt.update(
                            provided=True,
                            status=str(ev.status),
                            evidence=bool(
                                ev.quote
                                and ev.locator
                                and ev.url == page.url
                                and ev.content_sha256 == report["detail_sha256"]
                            ),
                        )
                        if field == "deadline":
                            receipt["precision"] = ev.precision
                            receipt["value"] = (
                                ev.value
                            )  # Validated ISO date, never raw website text.
                        if field in row:
                            exact = (
                                date_match(ev.value, row[field])
                                if field == "deadline"
                                else (norm(ev.value) in {norm(x) for x in row[field]})
                            )
                            receipt["correct"] = bool(exact and receipt["evidence"])
                            if field == "deadline" and row.get("early_close"):
                                receipt["capacity_caveat_in_evidence"] = "선착순" in (
                                    ev.quote or ""
                                )
            else:
                report["detail_diagnostics"] = ["NO_INDEPENDENT_TITLE"]
        except ChironError as exc:
            report["detail_failure"] = refusal(exc)
    else:
        report["detail_diagnostics"] = ["NO_VERIFIED_DETAIL_LINK"]
    report["requests"] = transport.request_limit - transport.remaining
    return report


def measure(emit):
    if hashlib.sha256(LOCK.read_bytes()).hexdigest() != LOCK_SHA:
        raise ValueError("University holdout lock mismatch")
    schools = json.loads(LOCK.read_bytes())["selection"]["selected"]
    panel = json.loads((HERE / "field_panel.json").read_text(encoding="utf-8"))
    if len(schools) != 10 or [r["school"] for r in panel] != [x["name"] for x in schools]:
        raise ValueError("University list differs from preregistration")
    with tempfile.TemporaryDirectory(prefix="chiron-discovery-") as folder:

        def discover(school):
            try:
                r = one(school, Path(folder), True)
            except Exception as exc:
                return {"school": school["name"], "status": "FAILED", "reason": type(exc).__name__}
            safe = {
                k: r[k]
                for k in (
                    "status",
                    "homepage_decoded",
                    "validated_rule",
                    "followup_reached",
                    "detail_titles_matched",
                    "usable_collector",
                    "transport_requests",
                    "stopped_at",
                    "reason",
                )
                if k in r
            }
            return dict(
                safe,
                school=school["name"],
                board_found=bool(r["board_candidate"]),
                causes=sorted({str(x["cause"]) for x in r["failures"] if x.get("cause")}),
            )

        def inspect(row):
            try:
                return labelled(row)
            except Exception as exc:
                return {
                    "school": row["school"],
                    "status": "FAILED",
                    "reason": type(exc).__name__,
                    **{
                        f: {"gold": f in row, "correct": False, "provided": False}
                        for f in ("deadline", "eligibility")
                    },
                }

        # Finish one arm before using the network for the other. At most two institutions at a time.
        with ThreadPoolExecutor(max_workers=2) as pool:
            primary = list(pool.map(discover, schools))
            for row in primary:
                emit("discovery", row)
            direct = list(pool.map(inspect, panel))
            for row in direct:
                emit("seeded_detail", row)
    metrics = {}
    for field in ("deadline", "eligibility"):
        labels = [r[field] for r in direct if r[field]["gold"]]
        correct = sum(r["correct"] for r in labels)
        returned = sum(r["provided"] for r in labels)
        metrics[field] = dict(
            gold=len(labels),
            provided=returned,
            correct=correct,
            precision=correct / returned if returned else None,
            provision=returned / len(labels) if labels else None,
        )
    accepted = sum(bool(x.get("usable_collector")) for x in primary)
    complete = accepted >= 8 and all(
        x["gold"] and x["correct"] == x["gold"] for x in metrics.values()
    )
    return dict(
        status="PASSED" if complete else "PARTIAL",
        nominated=len(schools),
        usable=accepted,
        homepages=sum(bool(x.get("homepage_decoded")) for x in primary),
        boards=sum(bool(x.get("board_found")) for x in primary),
        seeded_lists=sum(bool(x.get("listing_received")) for x in direct),
        seeded_details=sum(bool(x.get("detail_received")) for x in direct),
        seeded_parsed=sum(bool(x.get("detail_parsed")) for x in direct),
        fields=metrics,
        panel_sha256=LOCK_SHA,
    )
