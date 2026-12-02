"""Replay two known public boards and the worker's first post-repair collection."""

import argparse
import json
import platform
from hashlib import sha256
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from urllib.parse import parse_qs, urlsplit

from chiron.collection_admin import Capture
from chiron.collection_jobs import CollectionJobs
from chiron.collectors.discovery import auto_develop, discover_boards
from chiron.collectors.runtime import run_collection
from chiron.core import ChironError, Source
from chiron.engine_demo import LISTING, _bundle
from chiron.service import Chiron

HERE = Path(__file__).resolve().parent
INPUT = HERE / "inputs.json"
PAGES = json.loads(INPUT.read_bytes())


def generated(page):
    if "headings" in page:
        return "\n".join(page["headings"])
    if "rows" not in page:
        # Details are unavailable in the shareable, title-fingerprint-only replay.
        return ""
    header = '<ul class="board_header"><li><div class="inner"><span>Number</span><span class="subject">Title</span></div></li></ul>'
    rows = []
    for index, (url, title) in enumerate(page["rows"], 1):
        rows.append(
            f'<li><div class="inner"><span>{index}</span><div class="subject"><a href="{escape(url)}">{title}</a></div></div></li>'
        )
    step = 3 if "pageid=2" in page["url"] else 2
    return (
        '<div class="board-list">'
        + header
        + '<ul class="board_body">'
        + "".join(rows)
        + "</ul></div>"
        + f'<nav><a href="{escape(page["published_next"])}">{step}</a></nav>'
    )


def source(url):
    return Source("check-board", "공개 게시판", "external", url, "collection-engine", official=True)


def trace(directory, foundation):
    pages = {}
    for key, row in PAGES.items():
        if directory and (key != "foundation" or foundation):
            path = (
                foundation
                if key == "foundation"
                else directory / f"chiron033-heldout-history-{key}.html"
            )
            data = path.read_bytes()
            assert sha256(data).hexdigest() == row["decoded_file_sha256"], key
            pages[row["url"]] = data.decode()
        else:
            pages[row["url"]] = generated(row)
    return Capture(pages)


def board(capture, name, next_key, details, raw):
    url = PAGES[name]["url"]
    publisher = source(url)
    with TemporaryDirectory() as temp:
        store = Chiron(Path(temp)).public
        try:
            onboard = auto_develop(
                store, publisher, capture, mode="live_snapshot" if raw else "fixture"
            )
        except ChironError as exc:
            return {
                "validated": False,
                "code": exc.code,
                "cause": getattr(exc.__cause__, "code", None),
                "persisted": 0,
            }
        win = next((row for row in onboard["attempts"] if row["passed"]), None)
        if not win:
            return {"validated": False, "cause": onboard["code"], "persisted": 0}
        store.activate_rule(publisher.id, win["version"])
        scan, result = run_collection(
            publisher,
            win["rule"],
            capture,
            max_pages=2,
            max_details=details,
            mode="live_snapshot" if raw else "fixture",
        )
        store.apply([scan])

        # Pinned notices reappear with a different pageid; score them by the
        # published document uid and board path, independently of CHIRON's key.
        def identity(u):
            parts = urlsplit(u)
            return parts.netloc, parts.path, parse_qs(parts.query)["uid"][0]

        titles = {identity(row.url): row.title for row in scan.records}
        exact = []
        for key in (name, next_key):
            hits = 0
            for u, t in PAGES[key]["rows"]:
                returned = titles.get(identity(u))
                if returned and (sha256(returned.encode()).hexdigest() if raw else returned) == t:
                    hits += 1
            exact.append(hits)
        return {
            "validated": True,
            "holdout": {
                k: win[k] for k in ("expected", "returned", "precision_hits", "novel_holdout_rows")
            },
            "label_basis": onboard["label_basis"],
            "matched_against_independent_title_hashes": exact,
            "persisted": len(store.search(limit=100)["items"]),
            "detail_attempts": result["details_attempted"],
            "details_verified": result["details_parsed"],
            "reads": result["requests"],
            "request_kind": result["request_count_kind"],
            "listing_complete": result["listing_complete"],
            "diagnostics": [x["code"] for x in result["failures"]],
        }


def followup(mode):
    with TemporaryDirectory() as temp:
        store = Chiron(Path(temp)).public
        publisher = source(LISTING)
        result = auto_develop(store, publisher, _bundle(), mode="fixture")
        old = next(row["version"] for row in result["attempts"] if row["passed"])
        store.activate_rule(publisher.id, old)
        clock = [1_800_000_000]
        queue = CollectionJobs(store, clock=lambda: clock[0])
        queue.schedule(
            publisher.id,
            mode="fixture",
            max_pages=2,
            max_details=2,
            repair_policy="activate_validated",
        )

        def run(bundle):
            return queue.run_one(mode="fixture", fetcher_factory=lambda _: bundle)

        repaired = run(_bundle(changed=True))["repair"]
        new = repaired["candidate_version"]
        clock[0] += 2
        if mode == "operator_reactivated":
            store.activate_rule(publisher.id, old)
            store.activate_rule(publisher.id, new)
        capture = _bundle(changed=mode != "structure_reverted" and mode != "operator_reactivated")
        if mode == "robots":

            def denied(_):
                raise ChironError("ROBOTS_DISALLOWED", "restricted")

            capture.get = denied
        run(capture)
        status = queue.status()
        row = status["repairs"][0]
        return {
            "state": row["followup_state"],
            "cause": row["report"]["followup"]["code"],
            "pointer": "original" if store.rule(publisher.id)["version"] == old else "replacement",
            "paused": bool(status["schedules"][0]["suspended_reason"]),
            "next_action": row["report"]["next_action"],
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--foundation", type=Path)
    args = parser.parse_args()
    captured = trace(args.raw, args.foundation)
    sections = {}
    for key in ("home", "foundation"):
        row = PAGES[key]
        result = discover_boards(
            source(row["url"]),
            row["url"],
            Capture({row["url"]: generated(row)}),
            max_pages=1,
            max_depth=0,
        )
        sections[key] = [r["url"] for r in result["candidates"]]
    raw_home = PAGES["home"]["url"]
    homepage = discover_boards(source(raw_home), raw_home, captured, max_pages=1, max_depth=0)
    started = perf_counter()
    output = {
        "environment": [platform.platform(), platform.python_version()],
        "input_sha256": sha256(INPUT.read_bytes()).hexdigest(),
        "input_mode": "connector HTML replay" if args.raw else "minimized fixture",
        "transport_requests": 0,
        "heading_regions": sections,
        "snu_home_candidates": [r["url"] for r in homepage["candidates"]],
        "scholarship": board(
            captured, "board", "scholarship2", 2 if args.raw else 0, bool(args.raw)
        ),
        "notice_transfer": board(captured, "notice", "notice2", 0, bool(args.raw)),
        "synthetic_followup": {
            k: followup(k)
            for k in ("structure_reverted", "success", "robots", "operator_reactivated")
        },
    }
    output["comparison_seconds"] = round(perf_counter() - started, 3)
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
