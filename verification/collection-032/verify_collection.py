"""Replay the selected SNU observations through the operator CLI in an empty database."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from chiron.cli import execute, parser


def verify(directory, direct):
    def run(*args):
        return execute(parser().parse_args(["--data-dir", directory, *map(str, args)]))

    sample = Path(__file__).resolve().parent / "snu-sees"
    bundle = sample / "bundle.json"
    mode = ["--bundle", bundle, "--from-live-capture"]
    run("university-import", sample / "catalog.csv")
    selection = run("university-onboard", "서울대학교 지구환경과학부", "--activate", *mode)
    assert selection["active"] and selection["unattempted_candidates"] == 0
    failed, selected = selection["candidate_attempts"]
    assert failed["failure_code"] == "HOLDOUT_REQUIRED" and selected["validated"]
    winner = next(row for row in selection["attempts"] if row["passed"])
    assert winner["precision_hits"] == winner["expected"] == winner["novel_holdout_rows"] == 2
    source_id = selection["source_id"]
    passes = []
    for _ in range(2):
        collection = run("board-collect", source_id, "--pages", "2", "--details", "2", *mode)
        scan = collection["scans"][0]
        report = collection["diagnostics"]
        items = run("search", "--source-id", source_id)["items"]
        assert scan["status"] == "PARTIAL" and report["end_reason"] == "page_limit"
        assert report["pages_parsed"] == 2 and report["details_parsed"] == 2
        assert len(items) == 4 and all(item["modes"] == ["live_snapshot"] for item in items)
        deadlines = [item["evidence"]["deadline_at"] for item in items]
        assert [d["value"] for d in deadlines if d["status"] == "VERIFIED"] == [
            "2026-12-03T08:00:00+00:00"
        ]
        passes.append(
            {
                **{
                    key: report[key]
                    for key in (
                        "mode",
                        "pages_parsed",
                        "unique_records",
                        "details_attempted",
                        "details_parsed",
                        "details_unattempted",
                        "requests",
                        "request_count_kind",
                        "field_states",
                        "end_reason",
                    )
                },
                "status": scan["status"],
                "search_ids": sorted(item["id"] for item in items),
            }
        )
    assert passes[0] == passes[1]
    results = {
        "verified_at": datetime.now(UTC).isoformat(),
        "sample_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
        "sample_scope": json.loads(bundle.read_text(encoding="utf-8"))["metadata"],
        "candidate_attempts": selection["candidate_attempts"],
        "holdout": {
            "url": selection["holdout_url"],
            "label_basis": selection["label_basis"],
            "matched": winner["precision_hits"],
            "expected": winner["expected"],
            "novel": winner["novel_holdout_rows"],
        },
        "passes": passes,
    }
    if direct:
        results["reviewed_board_direct_https"] = run("refresh-public")
    return results


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument(
        "--direct", action="store_true", help="Also try the reviewed public HTTPS board"
    )
    with TemporaryDirectory(prefix="chiron-collection-replay-") as database:
        print(
            json.dumps(verify(database, options.parse_args().direct), ensure_ascii=False, indent=2)
        )
