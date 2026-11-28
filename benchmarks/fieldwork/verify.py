"""Validate the offline field observations and print counts with their units."""

import csv
import json
from collections import Counter
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
FIELDWORK = Path(__file__).resolve().parent


def load(name):
    return json.loads((FIELDWORK / name).read_text(encoding="utf-8"))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def official_url(url, domain):
    parts = urlsplit(url)
    hostname = parts.hostname or ""
    return (
        parts.scheme == "https"
        and parts.username is None
        and parts.password is None
        and (hostname == domain or hostname.endswith("." + domain))
    )


def audit():
    with (ROOT / "configs" / "universities.csv").open(encoding="utf-8-sig", newline="") as file:
        registry = list(csv.DictReader(file))
    schools = {r["학교명"] for r in registry}
    check(len(schools) == len(registry), "Duplicate school name in the candidate registry")
    for r in registry:
        check(r["status"] == "CANDIDATE", "Directory inclusion cannot promote a school")
        check(official_url(r["registry_source"], "kucss.or.kr"), "Missing directory source")
    board_rows = load("boards.json")["rows"]
    boards = {r["school"]: r for r in board_rows}
    check(len(boards) == len(board_rows), "Duplicate university in the sampled board set")
    check(boards.keys() <= schools, "Sampled board missing from candidate directory")
    records = load("notices.json")["records"]
    notices = {r["detail_url"]: r for r in records}
    check(len(notices) == len(records), "Duplicate detail URL in corroborated evidence")
    counts = Counter(r["school"] for r in notices.values())
    for board in board_rows:
        check(official_url(board["board_url"], board["institution_domain"]), "Off-domain board")
        check(counts[board["school"]] == board["detail_pairs"], "Board/detail count mismatch")
        check(
            (board["status"] == "LIST_AND_DETAIL_TITLE_DATE") == bool(board["detail_pairs"]),
            "Unsupported validation status",
        )
    for row in records:
        board = boards[row["school"]]
        check(row["board_url"] == board["board_url"], "Unexpected source listing")
        check(official_url(row["detail_url"], board["institution_domain"]), "Off-domain notice")
        check(row["publication_date_corroborated"] and row["title"], "Uncorroborated notice")
        date.fromisoformat(row["listed_on"])
    cases = load("deadline_labels.json")["cases"]
    check(len(cases) == len({c["case_id"] for c in cases}), "Duplicate deadline case ID")
    for case in cases:
        notice = notices[case["source_url"]]
        check(case["evidence"] and case["published_on"] == notice["listed_on"], "Missing evidence")
        check(
            case["title"] == notice["title"] and case["school"] == notice["school"],
            "Identity drift",
        )
        kind, value = case["expected_kind"], case["expected_value"]
        if kind == "date":
            date.fromisoformat(value)
        elif kind == "minute":
            check(
                datetime.fromisoformat(value).utcoffset().total_seconds() == 32400, "KST required"
            )
        else:
            check(value is None, "Unsupported single deadline in conditional or inapplicable case")
    holdouts = load("board_holdouts.json")["boards"]
    for board in holdouts:
        check(board["train"]["url"] != board["holdout"]["url"], "Page reused for holdout")
        host = boards[board["school"]]["institution_domain"]
        for page in (board["train"], board["holdout"]):
            check(official_url(page["url"], host), "Off-domain holdout page")
            urls = {post["url"] for post in page["posts"]}
            check(len(urls) == len(page["posts"]) >= 2, "Invalid holdout density or duplicate URL")
            check(all(official_url(url, host) for url in urls), "Off-domain holdout row")
            check(
                all(link["url"] not in urls for link in page["other_links"]),
                "Navigation overlaps a post",
            )
    return {
        "directory_candidates": len(schools),
        "sampled_universities": len(boards),
        "school_status": dict(Counter(r["status"] for r in board_rows)),
        "unique_notice_urls_with_title_and_publication_date": len(records),
        "deadline_cases": dict(Counter(c["expected_kind"] for c in cases)),
        "unseen_university_page_pairs": len(holdouts),
        "holdout_rows_per_board": {b["school"]: len(b["holdout"]["posts"]) for b in holdouts},
        "human_annotated_cases": 0,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
