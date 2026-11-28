"""Count bounded recovery and false empty decisions on explicitly synthetic incidents."""

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from corpus import DIRECTORY, ratio

sys.path.insert(0, str(DIRECTORY.parents[1] / "src"))

from chiron.collectors.network import Page  # noqa: E402
from chiron.collectors.runtime import run_collection  # noqa: E402
from chiron.core import ChironError, Health, Source  # noqa: E402

BASE = "https://example.org"
LIST = BASE + "/list"
DETAIL = BASE + "/notice/7"
CONFIG = {
    "format": "json",
    "items": "rows",
    "title": "name",
    "url": "href",
    "next": "next",
    "total": "total",
}
SOURCE = Source("eval:faults", "합성 게시판", "external", LIST, "evaluation", official=True)
TITLE = "장학 프로그램 합성 공고"
DETAIL_PAGE = Page(
    DETAIL, f"<article><h1>{TITLE}</h1><p>신청기간: 2026. 8. 1. ~ 2026. 8. 9.</p></article>"
)


def listing(rows, *, total=None, next_url=None):
    return Page(
        LIST, json.dumps({"rows": rows, "total": total, "next": next_url}), "application/json"
    )


ENTRY = {"name": TITLE, "href": DETAIL}
GOOD = listing([ENTRY], total=1)
EMPTY = listing([], total=0)


@dataclass
class Case:
    id: str
    responses: dict[str, tuple]
    expected: str
    listing_calls: int
    detail_calls: int = 0


def cases():
    return [
        Case(
            "timeout_then_content",
            {LIST: ("TIMEOUT", GOOD), DETAIL: (DETAIL_PAGE,)},
            "recovered",
            2,
            1,
        ),
        Case(
            "two_5xx_then_content",
            {LIST: ("SERVER_ERROR", "SERVER_ERROR", GOOD), DETAIL: (DETAIL_PAGE,)},
            "recovered",
            3,
            1,
        ),
        Case(
            "detail_temporary_connection",
            {LIST: (GOOD,), DETAIL: ("CONNECTION_ERROR", DETAIL_PAGE)},
            "recovered",
            1,
            2,
        ),
        Case("timeout_past_budget", {LIST: ("TIMEOUT",) * 3}, "failed", 3),
        Case("robots_prohibits", {LIST: ("ROBOTS_DISALLOWED",)}, "failed", 1),
        Case("robots_unknown", {LIST: ("ROBOTS_UNVERIFIED",)}, "failed", 1),
        Case("rate_limit", {LIST: ("RATE_LIMITED",)}, "failed", 1),
        Case("invalid_payload", {LIST: (Page(LIST, "<html>maintenance</html>"),)}, "failed", 1),
        Case(
            "rows_key_renamed",
            {LIST: (Page(LIST, '{"entries":[],"total":0}', "application/json"),)},
            "failed",
            1,
        ),
        Case(
            "unproven_empty", {LIST: (Page(LIST, '{"rows":[]}', "application/json"),)}, "failed", 1
        ),
        Case("count_disagrees", {LIST: (listing([], total=4),)}, "failed", 1),
        Case("repeated_page", {LIST: (listing([], total=2, next_url=LIST),)}, "failed", 1),
        Case("gone_detail", {LIST: (GOOD,), DETAIL: ("HTTP_ERROR",)}, "partial", 1, 1),
        Case(
            "different_detail",
            {
                LIST: (GOOD,),
                DETAIL: (Page(DETAIL, "<article><h1>다른 항목</h1><p>일정 2026.</p></article>"),),
            },
            "partial",
            1,
            1,
        ),
        Case("verified_zero_control", {LIST: (EMPTY,)}, "empty_control", 1),
    ]


class Replay:
    def __init__(self, responses):
        self.responses = responses
        self.calls = Counter()

    def get(self, url):
        index = self.calls[url]
        self.calls[url] += 1
        # An unexpected request must fail the experiment instead of returning empty.
        value = self.responses[url][index]
        if isinstance(value, str):
            raise ChironError(value, "Injected outcome")
        return value


def measure():
    rows = []
    for case in cases():
        replay = Replay(case.responses)
        scan, report = run_collection(SOURCE, CONFIG, replay, mode="fixture", retries=2)
        acceptable = {
            "recovered": scan.status == Health.WORKING and scan.details_checked == 1,
            "failed": scan.status not in {Health.EMPTY_VERIFIED, Health.WORKING}
            and not scan.records,
            "partial": scan.status == Health.PARTIAL
            and len(scan.records) == 1
            and scan.details_checked == 0,
            "empty_control": scan.status == Health.EMPTY_VERIFIED and not scan.records,
        }
        counts_match = replay.calls == Counter(
            {LIST: case.listing_calls, DETAIL: case.detail_calls}
        )
        rows.append(
            {
                "case": case.id,
                "expected": case.expected,
                "status": scan.status.value,
                "failure_code": scan.failure_code,
                "listing_calls": replay.calls[LIST],
                "detail_calls": replay.calls[DETAIL],
                "retry_attempts": len(report["recovery_attempts"]),
                "passed": acceptable[case.expected] and counts_match,
            }
        )
    recoverable = [row for row in rows if row["expected"] == "recovered"]
    unrecovered = [row for row in rows if row["expected"] in {"failed", "partial"}]
    return {
        "mode": "synthetic_fault_injection",
        "real_incidents_measured": 0,
        "scenario_contracts_passed": ratio(sum(row["passed"] for row in rows), len(rows)),
        "transient_recovery": ratio(sum(row["passed"] for row in recoverable), len(recoverable)),
        "false_empty_given_unresolved_incident": ratio(
            sum(row["status"] == Health.EMPTY_VERIFIED for row in unrecovered), len(unrecovered)
        ),
        "scenarios": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = measure()
    text = json.dumps(report, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        print(text)
    if not all(case["passed"] for case in report["scenarios"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
