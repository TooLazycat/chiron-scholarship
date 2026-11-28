"""Measure native public HTTPS. The homepage arm never receives a reference field or board URL."""

import argparse
import asyncio
import importlib.util
import json
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import unicodedata
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from benchmarks.operational.measure_universities import (  # noqa: E402
    LOCK,
    LOCK_SHA,
    Capture,
    one,
)
from chiron.collectors.discovery import auto_develop  # noqa: E402
from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.collectors.factory import Rule, _links, _read, matches_rule, post_identity  # noqa: E402
from chiron.collectors.formats import _proposals  # noqa: E402
from chiron.core import (  # noqa: E402
    ChironError,
    Health,
    Record,
    Scan,
    Source,
    canonical_url,
    digest,
)
from chiron.opportunities import OpportunityStore  # noqa: E402
from scripts.verify_environment import ObservedHTTPS, transport_stages  # noqa: E402

PANEL_LOCKS = {
    "regression": (
        "regression.json",
        "5a018819e491f03b3fe5078f37c7fd314a84d8ef6b4c5ff900e2cdac4e7b69c8",
    ),
    "independent": (
        "panel.json",
        "6d614223a358f8cdc7ac858363c9eba8e3e59d68c3584beb8b38d39a810db678",
    ),
}
FIELDS = {
    "deadline": "deadline_at",
    "eligibility": "eligibility",
}
DESCRIPTIVE_FIELDS = (
    "starts_at",
    "deadline_at",
    "required_conditions",
    "eligibility",
    "preferred_conditions",
    "organizer",
    "activity_starts_at",
    "activity_ends_at",
    "application_url",
    "opportunity_status",
)
STOP_HOST = {
    "ROBOTS_UNVERIFIED",
    "BLOCKED",
    "RATE_LIMITED",
    "LOGIN_REQUIRED",
    "CAPTCHA",
    "DNS_ERROR",
    "TLS_ERROR",
    "CONNECTION_ERROR",
    "TIMEOUT",
    "BUDGET_EXHAUSTED",
}


def now():
    return datetime.now(UTC).isoformat()


def load_panel(panel):
    name, expected = PANEL_LOCKS[panel]
    data = (HERE / name).read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError("Frozen evaluation file digest differs from its pre-registration")
    obj = json.loads(data)
    if panel == "independent":
        return obj["schools"]
    lock = LOCK.read_bytes()
    if sha256(lock).hexdigest() != LOCK_SHA:
        raise ValueError("Historical homepage selection digest mismatch")
    homes = {x["name"]: x for x in json.loads(lock)["selection"]["selected"]}
    if len(obj) != len(homes) or {x["school"] for x in obj} != set(homes):
        raise ValueError("Historical study population mismatch")
    return [
        row
        | {
            "home_url": homes[row["school"]]["homepage"],
            "rank_sha256": homes[row["school"]]["rank_sha256"],
        }
        for row in obj
    ]


def norm(value):
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def ratio(hits, total):
    return {"numerator": hits, "denominator": total, "ratio": hits / total if total else None}


class VisibleText(HTMLParser):
    """Compare an excerpt with decoded text, independently of the field parser."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.chunks = []
        self.skip = None

    def handle_starttag(self, tag, attrs):
        if self.skip is None and tag in {"script", "style", "template", "noscript"}:
            self.skip = tag

    def handle_endtag(self, tag):
        if self.skip == tag:
            self.skip = None

    def handle_data(self, data):
        if self.skip is None:
            self.chunks.append(data)


def same_date(value, expected):
    if "T" not in expected:
        return value == expected
    try:
        actual = datetime.fromisoformat(value)
        gold = datetime.fromisoformat(expected)
        return actual.tzinfo is not None and gold.tzinfo is not None and actual == gold
    except (TypeError, ValueError):
        return False


def field_scores(gold, record=None, page=None):
    visible = ""
    if page is not None:
        parser = VisibleText()
        parser.feed(page.html)
        parser.close()
        visible = norm("".join(parser.chunks))
    scores = {}
    for field, key in FIELDS.items():
        expected = gold.get(field)
        known = gold.get("field_status", {}).get(field, "present" if expected else "unknown")
        ev = record.evidence.get(key) if record else None
        provided = bool(ev and ev.value)
        receipt = {
            "reference": known,
            "provided": provided,
            "correct": None,
            "outcome": "SOURCE_UNVERIFIED" if page is None else "NO_CONFIRMED_DETAIL",
        }
        scores[field] = receipt
        if not provided:
            if record is not None:
                receipt["outcome"] = {
                    "present": "PRESENT_NOT_EXTRACTED",
                    "absent_from_visible_html": "ABSENCE_CONSISTENT",
                }.get(known, "NOT_ADJUDICATED")
            continue
        valid_quote = bool(
            page
            and ev.quote
            and ev.locator
            and ev.content_sha256 == digest(page.html.encode())
            and canonical_url(ev.url) == canonical_url(page.url)
            and norm(ev.quote) in visible
        )
        correct = False
        if known == "present" and valid_quote:
            if field == "deadline":
                precision = "datetime" if "T" in expected else "date"
                correct = ev.precision == precision and same_date(ev.value, expected)
            else:
                variants = {norm(x) for x in expected}
                groups = gold.get("eligibility_required_groups")
                correct = norm(ev.value) in variants or bool(
                    groups
                    and all(any(norm(term) in norm(ev.value) for term in group) for group in groups)
                )
        receipt.update(
            correct=correct if known != "unknown" else None,
            source_evidence=valid_quote,
            status=str(ev.status),
            value_sha256=digest(ev.value),
            source_url_sha256=digest(canonical_url(ev.url)),
            document_sha256=ev.content_sha256,
            excerpt_sha256=digest(ev.quote) if ev.quote else None,
            locator=ev.locator,
            outcome="RETURNED",
        )
        if field == "deadline":
            # Record only normalized calendar values, never free text from a bulletin.
            receipt.update(value=ev.value, precision=ev.precision)
            if gold.get("early_close"):
                mode = record.evidence.get("deadline_mode")
                receipt["capacity_caveat_in_evidence"] = valid_quote and (
                    "선착순" in (ev.quote or "")
                    or bool(
                        mode
                        and mode.value == "first_come"
                        and mode.locator
                        and mode.quote
                        and canonical_url(mode.url) == canonical_url(ev.url)
                        and mode.content_sha256 == ev.content_sha256
                        and "선착순" in mode.quote
                        and norm(mode.quote) in visible
                    )
                )
    return scores


async def mcp_readback(directory, stored):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    server = StdioServerParameters(
        command=sys.executable,
        args=[
            "-B",
            str(ROOT / "run_chiron.py"),
            "--data-dir",
            str(directory),
            "mcp",
            "--collection",
        ],
        cwd=ROOT,
        env={"CHIRON_FREEZE": "1", "PYTHONUTF8": "1"},
    )
    checked = []
    with open(os.devnull, "w") as err:
        async with (
            asyncio.timeout(30),
            stdio_client(server, errlog=err) as (rx, tx),
            ClientSession(rx, tx) as client,
        ):
            init = await client.initialize()
            for value in stored:
                key = value["id"]
                matches = await client.call_tool(
                    "search_opportunities",
                    {
                        "keyword": value["title"][:100],
                        "limit": 20,
                    },
                )
                detail = await client.call_tool("get_opportunity", {"opportunity_id": key})
                evidence = await client.call_tool(
                    "get_opportunity_evidence", {"opportunity_id": key}
                )
                hits = (matches.structuredContent or {}).get("items", [])
                checked.append(
                    {
                        "id": key,
                        "search": not matches.isError and any(x["id"] == key for x in hits),
                        "detail": not detail.isError and detail.structuredContent == value,
                        "evidence": not evidence.isError
                        and evidence.structuredContent
                        == {"id": key, "evidence": value["evidence"]},
                    }
                )
    passed = all(row["detail"] and row["evidence"] and row["search"] for row in checked)
    return {
        "status": "PASSED" if checked and passed else "FAILED",
        "protocol": init.protocolVersion,
        "records": checked,
    }


def persist_and_query(scan, records):
    valid = []
    with tempfile.TemporaryDirectory(prefix="chiron-public-readback-") as tmp:
        path = Path(tmp)
        db = OpportunityStore(path)
        db.apply([scan])
        for record in records:
            saved = db.get(record.key)
            if saved["canonical_url"] != canonical_url(record.official_url or record.url) or any(
                saved["evidence"].get(key) != ev.export(scan.observed_at)
                for key, ev in record.evidence.items()
            ):
                return {
                    "sqlite": "FAILED",
                    "mcp": {"status": "NOT_ATTEMPTED"},
                    "verified_records": 0,
                }
            valid.append(saved)
        if not valid:
            return {
                "sqlite": "NO_VERIFIED_DETAIL",
                "mcp": {"status": "NOT_ATTEMPTED"},
                "verified_records": 0,
            }
        if importlib.util.find_spec("mcp") is None:
            wire = {"status": "BLOCKED", "reason": "MCP_SDK_UNAVAILABLE"}
        else:
            try:
                wire = asyncio.run(mcp_readback(path, valid))
            except (ExceptionGroup, OSError, RuntimeError, TimeoutError) as exc:
                wire = {"status": "FAILED", "reason": type(exc).__name__}
        return {
            "sqlite": "PASSED",
            "verified_records": len(valid),
            "mcp": wire,
            "field_counts": {
                key: sum(row["evidence"].get(key, {}).get("value") is not None for row in valid)
                for key in DESCRIPTIVE_FIELDS
            },
        }


def home_readback(scan, selected, cache):
    pages = {canonical_url(key): page for key, page in cache.pages.items()}
    records, both_fields = [], 0
    for record in scan.records:
        key = canonical_url(record.url)
        page = pages.get(key)
        title = record.evidence.get("title")
        if (
            key not in selected
            or page is None
            or not title
            or title.content_sha256 != digest(page.html.encode())
        ):
            continue
        records.append(record)
        field_observations = field_scores({}, record, page)
        both_fields += all(x.get("source_evidence") for x in field_observations.values())
    report = persist_and_query(scan, records)
    report["same_detail_with_both_field_excerpts"] = both_fields
    report["scan_was_empty"] = scan.status == Health.EMPTY_VERIFIED
    return report


def bulletin_signature(url, title):
    return digest(canonical_url(url) + "\0" + norm(title))


def observed_bulletins(pages, hosts):
    receipts = set()
    for page in pages:
        try:
            receipts.update(
                bulletin_signature(link.url, link.title)
                for link in _links(page, _read(page), hosts)
            )
        except ChironError:
            continue
    return receipts


def homepage_arm(school, homepage, rank):
    # No sentinel URL, expected title, publication date or field value enters this arm.
    with tempfile.TemporaryDirectory(prefix="chiron-homepage-") as tmp:
        row = one(
            {"homepage": homepage, "name": school, "rank_sha256": rank},
            Path(tmp),
            True,
            inspect_scan=home_readback,
            inspect_listings=observed_bulletins,
            retain_capture=False,
            observe_transport=True,
        )
    result = {
        k: row[k]
        for k in (
            "status",
            "transport",
            "transport_events",
            "homepage_decoded",
            "candidates_observed",
            "validated_rule",
            "usable_collector",
            "followup_reached",
            "detail_titles_matched",
            "details_checked",
            "rule_attempts",
            "reason",
            "reason_cause",
            "stopped_at",
            "transport_requests",
            "elapsed_ms",
            "scan_status",
            "engine_failure_code",
            "readback",
        )
        if k in row
    }
    # No dynamically discovered query strings or page text leave this process.
    result["published_links"] = row.get("published_links", set())
    result["board_discovered"] = bool(row["board_candidate"])
    if row["board_candidate"]:
        result["board_url_sha256"] = digest(row["board_candidate"])
    result["failures"] = [
        {"host": urlsplit(f["url"]).hostname, "code": f["code"], "cause": f.get("cause")}
        for f in row["failures"]
    ]
    result["detail_witnesses"] = [
        dict(
            id_sha256=digest(x["url"]),
            decoded=x["decoded"],
            primary_title_basis=x["primary_title_basis"],
        )
        for x in row.get("detail_observations", [])
    ]
    return result


def same_post(left, right, rules, source):
    if canonical_url(left) == canonical_url(right):
        return True
    return any(
        matches_rule(left, rule)
        and matches_rule(right, rule)
        and post_identity(left, rule, source) == post_identity(right, rule, source)
        for rule in rules
    )


def listing_target(page, source, hosts, reference, expected_title):
    rules = [Rule(**x["rule"]) for x in _proposals(page, hosts) if x["format"] == "html"]
    for link in _links(page, _read(page), hosts):
        if expected_title and norm(link.title) != norm(expected_title):
            continue
        if reference and not same_post(link.url, reference, rules, source):
            continue
        if reference or expected_title:
            return link
    return None


def seeded_arm(row):
    start = now()
    board, ref, title = row["listing_url"], row.get("detail_url"), row.get("sample_title")
    hosts = frozenset(urlsplit(url).hostname for url in (board, ref) if url)
    key = "seed-" + digest(board)[:16]
    source = Source(
        key,
        row["school"],
        "university",
        board,
        "html",
        key,
        True,
        approved_hosts=tuple(sorted(hosts)),
    )
    transport = ObservedHTTPS(source, seconds=45, requests=10)
    cache = Capture(transport)
    out = {
        "started_at": start,
        "list_received": False,
        "sentinel_on_list": False,
        "has_reference": bool(ref and title),
        "has_fixed_detail_url": bool(ref),
        "detail_received": False,
        "detail_identity": False,
        "fields": field_scores(row),
        "pagination": {"status": "NOT_ATTEMPTED"},
        "readback": {"sqlite": "NOT_ATTEMPTED", "mcp": {"status": "NOT_ATTEMPTED"}},
    }
    stopped_hosts = set()
    pages = []
    stage = "listing"
    try:
        page = cache.get(board)
        out["list_received"] = True
        pages.append(page)
        stage = "pagination"
        with tempfile.TemporaryDirectory(prefix="chiron-seeded-rule-") as tmp:
            report = auto_develop(
                OpportunityStore(Path(tmp)), source, cache, mode="live", frozen=True
            )
        second = cache.pages.get(report["holdout_url"])
        if second is not None:
            pages.append(second)
        winner = next(
            (x for x in report["attempts"] if x["passed"] and x.get("novel_holdout_rows", 0) >= 2),
            None,
        )
        out["pagination"] = {
            "status": "PASSED" if winner else "FAILED",
            "verified_novel_records": winner["novel_holdout_rows"] if winner else 0,
            "reason": None if winner else "RULE_UNVERIFIED",
        }
    except ChironError as exc:
        out[stage + "_failure"] = {"code": exc.code, "cause": getattr(exc.__cause__, "code", None)}
        if stage == "pagination":
            out["pagination"]["status"] = "UNVERIFIED"
        if exc.code in STOP_HOST:
            stopped_hosts.add(urlsplit(board).hostname)

    # Discover matches before reading the fixed detail, never insert its ID into a listing.
    for page in pages:
        try:
            link = listing_target(page, source, hosts, ref, title)
        except ChironError as exc:
            out["listing_parser_failure"] = exc.code
            continue
        if link:
            out["sentinel_on_list"] = True
            ref, title = link.url, link.title
            break
    out["detail_route"] = (
        "published_list_link"
        if out["sentinel_on_list"]
        else ("fixed_reference_only" if ref else "no_published_detail")
    )
    if ref and urlsplit(ref).hostname not in stopped_hosts:
        try:
            page = cache.get(ref)
            out.update(detail_received=True, detail_sha256=digest(page.html.encode()))
            out["fields"] = field_scores(row, page=page)
            if title:
                record = Record(digest(ref), ref, title, ("general",), ref)
                result = extract_detail(
                    record,
                    page.html,
                    source=source,
                    page_url=page.url,
                    content_type=page.media_type,
                )
                out["detail_identity"] = bool(result.parsed and result.identity_confirmed)
                out["detail_warnings"] = list(result.warnings)
                if out["detail_identity"]:
                    captured = result.record
                    out["fields"] = field_scores(row, captured, page)
                    # Persist this directly addressed detail as a partial single-resource scan.
                    # A known address does not prove that a board is complete or posted it today.
                    scan = Scan(
                        source,
                        Health.PARTIAL,
                        now(),
                        (captured,),
                        start,
                        window="one preselected public detail, seeded HTTPS",
                        truncated=True,
                        details_checked=1,
                        mode="live",
                    )
                    for field in out["fields"].values():
                        if field["provided"]:
                            field["observed_at"] = scan.observed_at
                    out["readback"] = persist_and_query(scan, [captured])
        except ChironError as exc:
            out["detail_failure"] = {
                "code": exc.code,
                "cause": getattr(exc.__cause__, "code", None),
            }
    else:
        out["detail_failure"] = {"code": "PRIOR_HOST_FAILURE" if ref else "NO_VERIFIED_DETAIL_LINK"}
    out["transport"] = transport_stages(transport.events, transport.decisions)
    out["transport_events"] = transport.events
    out["requests"] = transport.request_limit - transport.remaining
    out["finished_at"] = now()
    return out


def summarize(rows):
    n = len(rows)
    homes = [r["homepage"] for r in rows]
    seeds = [r["seeded"] for r in rows]
    metrics = {
        "home_reached": ratio(sum(x["homepage_decoded"] for x in homes), n),
        "home_board": ratio(sum(x["board_discovered"] for x in homes), n),
        "home_rule": ratio(sum(x["validated_rule"] for x in homes), n),
        "home_usable": ratio(sum(x["usable_collector"] for x in homes), n),
        "home_full_pipeline": ratio(
            sum(
                x["usable_collector"]
                and x.get("readback", {}).get("verified_records") == 2
                and x.get("readback", {}).get("mcp", {}).get("status") == "PASSED"
                for x in homes
            ),
            n,
        ),
        "home_both_fields_through_mcp": ratio(
            sum(
                x["usable_collector"]
                and x.get("readback", {}).get("mcp", {}).get("status") == "PASSED"
                and bool(x["readback"]["same_detail_with_both_field_excerpts"])
                for x in homes
            ),
            n,
        ),
        "seeded_published_link_both_fields_through_mcp": ratio(
            sum(
                x["sentinel_on_list"]
                and x["pagination"]["status"] == "PASSED"
                and x["readback"]["mcp"]["status"] == "PASSED"
                and all(v.get("source_evidence") for v in x["fields"].values())
                for x in seeds
            ),
            n,
        ),
        "seeded_list_reach": ratio(sum(x["list_received"] for x in seeds), n),
        "seeded_pagination": ratio(sum(x["pagination"]["status"] == "PASSED" for x in seeds), n),
        "fixed_list_sentinel_recall": ratio(
            sum(x["sentinel_on_list"] for x in seeds if x["has_reference"]),
            sum(x["has_reference"] for x in seeds),
        ),
        "fixed_published_sentinel_recall": ratio(
            sum(
                r["homepage"].get("sentinel_on_observed_page", False)
                or r["seeded"]["sentinel_on_list"]
                for r in rows
                if r["seeded"]["has_reference"]
            ),
            sum(x["has_reference"] for x in seeds),
        ),
        "known_detail_reach": ratio(
            sum(x["detail_received"] for x in seeds if x["has_fixed_detail_url"]),
            sum(x["has_fixed_detail_url"] for x in seeds),
        ),
        "known_detail_identity": ratio(
            sum(x["detail_identity"] for x in seeds if x["has_reference"]),
            sum(x["has_reference"] for x in seeds),
        ),
        "seeded_sqlite_and_mcp": ratio(
            sum(x["readback"]["mcp"]["status"] == "PASSED" for x in seeds if x["has_reference"]),
            sum(x["has_reference"] for x in seeds),
        ),
        "home_net_failure_codes": dict(
            Counter((e.get("cause") or e["code"]) for h in homes for e in h.get("failures", []))
        ),
    }
    empty_claims = [x for x in homes if "scan_status" in x]
    metrics["failure_reported_empty"] = ratio(
        sum(
            x["scan_status"] == "EMPTY_VERIFIED" and bool(x.get("engine_failure_code"))
            for x in empty_claims
        ),
        len(empty_claims),
    )
    # Output-level unknowns (including a denied homepage that could never start a scan)
    # and the narrower product-Scan metric above have different denominators.
    failed_observations = [
        x for x in homes if x["status"] == "UNVERIFIED" or x.get("engine_failure_code")
    ]
    metrics["unavailable_home_reported_empty"] = ratio(
        sum(x.get("scan_status") == "EMPTY_VERIFIED" for x in failed_observations),
        len(failed_observations),
    )
    return metrics | summarize_fields([x["fields"] for x in seeds])


def summarize_fields(field_results):
    metrics = {}
    for field in FIELDS:
        scores = [x[field] for x in field_results]
        applicable = [x for x in scores if x["reference"] == "present"]
        adjudicated = [x for x in scores if x["provided"] and x["reference"] != "unknown"]
        metrics[field] = {
            "provision": ratio(sum(x["provided"] for x in applicable), len(applicable)),
            "accuracy": ratio(sum(x["correct"] is True for x in adjudicated), len(adjudicated)),
            "absent_but_returned": sum(
                x["provided"] and x["reference"] == "absent_from_visible_html" for x in scores
            ),
            "ungraded_returns": sum(x["provided"] and x["reference"] == "unknown" for x in scores),
        }
    return metrics


def source_revision():
    def git(*args):
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True, timeout=10
        ).stdout.strip()

    head = git("rev-parse", "HEAD")
    dirty = git(
        "status",
        "--porcelain",
        "--untracked-files=all",
        "--",
        "src",
        "run_chiron.py",
        "benchmarks/hardening_022",
        "benchmarks/operational/measure_universities.py",
        "benchmarks/operational/university_holdout.json",
        "scripts/verify_environment.py",
    )
    if dirty:
        raise ValueError("Validation requires committed collector and measurement inputs")
    return head


def evaluate(rows, panel, commit):
    def visit(row):
        home = homepage_arm(row["school"], row["home_url"], row["rank_sha256"])
        observed = home.pop("published_links")
        home["sentinel_on_observed_page"] = bool(
            row.get("detail_url")
            and row.get("sample_title")
            and bulletin_signature(row["detail_url"], row["sample_title"]) in observed
        )
        return {"school": row["school"], "homepage": home, "seeded": seeded_arm(row)}

    start = now()
    with ThreadPoolExecutor(max_workers=2) as pool:
        data = list(pool.map(visit, rows))
    metrics = summarize(data)
    usable = metrics["home_full_pipeline"]["ratio"] or 0
    reach = metrics["seeded_list_reach"]["numerator"] + metrics["home_reached"]["numerator"]
    reach += metrics["known_detail_reach"]["numerator"]
    status = "PARTIAL" if reach else "BLOCKED"
    if not reach and any(
        x["seeded"]["transport"]["tls"]["status"] == "PASSED"
        and x["seeded"].get("listing_failure", {}).get("code")
        in {"INVALID_RESPONSE", "UNSUPPORTED", "DETAIL_PARSE_FAILED"}
        for x in data
    ):
        status = "FAILED"
    if reach and not usable and not any(x["seeded"]["detail_identity"] for x in data):
        status = "FAILED"
    regression_gates = {}
    if panel == "regression":
        by_school = {x["school"]: x["seeded"] for x in data}
        scnu = by_school["국립순천대학교"]
        regression_gates = {
            "scnu_deadline_with_caveat_and_cohort": (
                scnu["fields"]["deadline"].get("correct") is True
                and scnu["fields"]["deadline"].get("capacity_caveat_in_evidence") is True
                and scnu["fields"]["eligibility"].get("correct") is True
                and scnu["readback"]["mcp"]["status"] == "PASSED"
            ),
            "kookmin_detail_identity": by_school["국민대학교"]["detail_identity"],
            "joongbu_new_page_ids": by_school["중부대학교"]["pagination"]["status"] == "PASSED",
        }
    if all(
        (
            all(regression_gates.values()),
            usable >= 0.8,
            (metrics["fixed_published_sentinel_recall"]["ratio"] or 0) >= 0.9,
            (metrics["deadline"]["provision"]["ratio"] or 0) >= 0.85,
            (metrics["deadline"]["accuracy"]["ratio"] or 0) >= 0.98,
            metrics["failure_reported_empty"]["numerator"] == 0,
        )
    ):
        status = "PASSED"
    return {
        "schema_version": 1,
        "mode": "direct_https",
        "panel": panel,
        "panel_sha256": PANEL_LOCKS[panel][1],
        "git_commit": commit,
        "system": platform.system(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "started_at": start,
        "finished_at": now(),
        "status": status,
        "metrics": metrics,
        "named_regression_targets_met": regression_gates,
        "schools": data,
        "scope": {
            "home": "official homepage only, first discovered board, two novel detail headings",
            "seeded": "separately fixed source board, first and published follow-up page, then known detail",
            "requests_including_robots_per_school": {"home": 10, "seeded": 10},
            "seconds_per_transport": 45,
            "concurrent_schools": 2,
            "score_denominator": "all frozen schools, including denied and unavailable sources",
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=PANEL_LOCKS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if os.environ.get("CHIRON_FREEZE") == "1":
            raise ValueError("CHIRON_FREEZE blocks live collection")
        commit = source_revision()
        if args.output.resolve().is_relative_to(ROOT) or args.output.exists():
            raise ValueError("Choose a new report path outside the source checkout")
        result = evaluate(load_panel(args.panel), args.panel, commit)
        if source_revision() != commit:
            raise ValueError("The Git revision changed during this attempt")
    except (
        ChironError,
        OSError,
        subprocess.SubprocessError,
        sqlite3.Error,
        TypeError,
        ValueError,
        KeyError,
    ) as exc:
        # Never turn a measurement bug or unreadable lock into a network failure.
        # These messages are local preconditions, never text supplied by a website.
        known = {
            "CHIRON_FREEZE blocks live collection",
            "Validation requires committed collector and measurement inputs",
            "Choose a new report path outside the source checkout",
            "The Git revision changed during this attempt",
        }
        reason = str(exc) if str(exc) in known else type(exc).__name__
        print(f"Measurement failed: {reason}", file=sys.stderr)
        return 3
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {"panel": args.panel, "status": result["status"], "metrics": result["metrics"]},
            ensure_ascii=False,
        )
    )
    return {"PASSED": 0, "FAILED": 1, "PARTIAL": 1, "BLOCKED": 2}[result["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
