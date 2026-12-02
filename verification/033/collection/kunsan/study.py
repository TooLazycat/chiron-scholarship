"""Replay the published Kunsan link shape with synthetic text on two reduced pages."""

import json
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs, urlsplit

from chiron.collection_admin import Capture
from chiron.collection_jobs import CollectionJobs
from chiron.collectors.discovery import auto_develop
from chiron.collectors.runtime import run_collection
from chiron.core import ChironError, Source
from chiron.service import Chiron

ROOT = "https://www.kunsan.ac.kr/electrical/board/"
BOARD = "boardId=BBS_0000325"
MENU = "menuCd=DOM_000007904001000000&orderBy=REGISTER_DATE+DESC&paging=ok"
# First two pinned items and first four numbered items from each publisher listing.
IDS = (
    (1386448, 1385954, 1390422, 1390145, 1390126, 1389811),
    (1386448, 1385954, 1388648, 1388077, 1388068, 1387761),
)


def listing(page):
    return f"{ROOT}list.kunsan?{BOARD}&{MENU}&startPage={page}"


def sample(key="dataSid", variant="normal"):
    pages = {}
    for index, ids in enumerate(IDS, 1):
        if index == 2 and variant == "repeated_page":
            ids = IDS[0]
        rows = []
        for row_id in ids:
            address = f"{ROOT}view.kunsan?{BOARD}&{key}={row_id}&{MENU}&startPage={index}"
            title = f"공고 {row_id}"
            rows.append(
                f'<tr><td>{row_id}</td><td><a href="{escape(address)}">{title}</a></td></tr>'
            )
        target = listing(index + 1)
        number = index + 1
        if variant == "wrong_board":
            target = target.replace("BBS_0000325", "BBS_OTHER")
        if variant == "jump":
            target = listing(index + 2)
        if variant == "wrong_label":
            number += 1
        if variant == "different_filter":
            target += "&keyword=other"
        if variant == "disabled_flag":
            target = target.replace("paging=ok", "paging=off")
        pages[listing(index)] = (
            "<table><tr><th>번호</th><th>제목</th></tr>"
            + "".join(rows)
            + f'</table><nav><a href="{escape(target)}">{number}</a></nav>'
        )
    return Capture(pages)


def observe(publisher, variant):
    with TemporaryDirectory() as tmp:
        store = Chiron(Path(tmp)).public
        trace = sample(variant=variant)
        try:
            result = auto_develop(store, publisher, trace, mode="fixture", frozen=True)
        except ChironError as exc:
            return {"validated": False, "reason": getattr(exc.__cause__, "code", exc.code)}
        if not result["validated"]:
            return {"validated": False, "reason": result["attempts"][0]["code"]}
        candidate = next(row for row in result["attempts"] if row["passed"])
        scan, stages = run_collection(
            publisher, candidate["rule"], trace, mode="fixture", max_pages=2, max_details=0
        )
        observed = [int(parse_qs(urlsplit(r.url).query)["dataSid"][0]) for r in scan.records]
        return {
            "validated": True,
            "training_rows": len(IDS[0]),
            "holdout_rows": candidate["expected"],
            "holdout_exact": candidate["precision_hits"],
            "holdout_new": candidate["novel_holdout_rows"],
            "pages_parsed": stages["pages_parsed"],
            "unique_records": len(observed),
            "duplicate_occurrences": stages["duplicate_rows"],
            "published_ids_exact": sorted(observed) == sorted(set(IDS[0] + IDS[1])),
        }


def repair_reversal(publisher):
    with TemporaryDirectory() as tmp:
        store = Chiron(Path(tmp)).public
        try:
            onboarding = auto_develop(store, publisher, sample(), mode="fixture")
        except ChironError as exc:
            return {"executed": False, "reason": getattr(exc.__cause__, "code", exc.code)}
        original = next(item["version"] for item in onboarding["attempts"] if item["passed"])
        store.activate_rule(publisher.id, original)
        clock = [1_800_000_000]
        queue = CollectionJobs(store, clock=lambda: clock[0])
        queue.schedule(
            publisher.id,
            mode="fixture",
            max_pages=2,
            max_details=0,
            repair_policy="activate_validated",
        )
        changed = queue.run_one(mode="fixture", fetcher_factory=lambda _: sample("articleId"))[
            "repair"
        ]
        activated = (
            changed["candidate_version"] != original
            and store.rule(publisher.id)["version"] == changed["candidate_version"]
        )
        clock[0] += 2
        queue.run_one(mode="fixture", fetcher_factory=lambda _: sample())
        status = queue.status()["repairs"][0]
        return {
            "executed": True,
            "candidate_activated": activated,
            "followup_state": status["followup_state"],
            "next_action": status["report"]["next_action"],
            "active_is_original": store.rule(publisher.id)["version"] == original,
        }


if __name__ == "__main__":
    board = Source(
        "kunsan-study",
        "국립군산대 전기공학과",
        "external",
        listing(1),
        "collection-engine",
        official=True,
    )
    variants = (
        "normal",
        "wrong_board",
        "jump",
        "wrong_label",
        "different_filter",
        "disabled_flag",
        "repeated_page",
    )
    report = {name: observe(board, name) for name in variants}
    report["synthetic_reversal"] = repair_reversal(board)
    print(json.dumps(report, ensure_ascii=False, indent=2))
