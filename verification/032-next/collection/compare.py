"""Compare the operator CLI on identical public captures, in fresh temporary databases."""

import argparse
import hashlib
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from chiron import opportunities
from chiron.cli import execute, parser
from chiron.collectors import factory, legacy
from chiron.core import ChironError

HERE = Path(__file__).resolve().parent
MANIFEST = HERE.parents[1] / "prebuilder-oss" / "new-source" / "sites.json"


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    return str(path)


def run(db, *args):
    return execute(parser().parse_args(["--data-dir", str(db), *args]))


def foundation(directory, db):
    site = next(site for site in json.loads(MANIFEST.read_text()) if site["id"] == "hyupsung")
    pages = {}
    for index in (2, 3, 4, 5):
        row = site["pages"][index]
        data = (directory / row["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == row["sha256"]
        pages[row["url"]] = data.decode()
    first = site["pages"][2]["url"]
    source = write(
        db / "source.json",
        {
            "id": "hyupsung-board",
            "name": site["name"],
            "kind": "external",
            "listing_url": first,
            "adapter": "collection-engine",
            "official": True,
        },
    )
    mode = ["--bundle", write(db / "pages.json", {"pages": pages}), "--from-live-capture"]
    try:
        onboard = run(
            db, "board-auto", source, "--labels", str(HERE / "hyupsung-page2-labels.json"), *mode
        )
    except ChironError as exc:
        return {
            "validated": False,
            "code": exc.code,
            "cause": getattr(exc.__cause__, "code", None),
            "persisted": len(run(db, "search")["items"]),
        }
    winner = next(row for row in onboard["attempts"] if row["passed"])
    run(db, "board-activate", "hyupsung-board", winner["version"], "--approve")
    scans = []
    for _ in range(2):
        result = run(db, "board-collect", "hyupsung-board", "--pages", "2", "--details", "2", *mode)
        report = result["diagnostics"]
        scans.append(
            {
                key: report[key]
                for key in (
                    "pages_parsed",
                    "unique_records",
                    "listing_complete",
                    "details_attempted",
                    "details_parsed",
                    "request_count_kind",
                    "requests",
                    "failures",
                    "field_states",
                )
            }
        )
    assert scans[0] == scans[1]
    return {
        "validated": onboard["validated"],
        "label_basis": onboard["label_basis"],
        "holdout_url": onboard["holdout_url"],
        "holdout": {
            key: winner[key]
            for key in (
                "expected",
                "returned",
                "precision_hits",
                "novel_holdout_rows",
                "labels_sha256",
                "published_holdout",
                "training_sha256",
                "holdout_sha256",
            )
        },
        "collection": scans[0],
        "persisted": len(run(db, "search", "--limit", "100")["items"]),
    }


def inha(path, health):
    original = path.read_bytes()
    snapshot = json.loads(original)
    listed = snapshot["recent"]["notices"]
    assert len(listed) == 3 and all(row["source"] == "inha-ee" for row in listed)
    cases = {}
    for case in ("observed", "substituted_title", "reported_failure", "different_url"):
        test = deepcopy(snapshot)
        for index, item in enumerate(test["details"]):
            detail = item["notice"]
            other = snapshot["details"][(index + 1) % len(listed)]["notice"]
            if case == "substituted_title":
                detail["title"] = other["title"]
            elif case == "reported_failure":
                detail["detail_failure"] = "HTTP_ERROR"
            elif case == "different_url":
                detail["url"] = other["url"]
        with TemporaryDirectory() as tmp:
            db = Path(tmp)
            file = write(db / "capture.json", test)
            out = run(db, "import-legacy", "inha", file, "--live-snapshot")
            rows = run(db, "search", "--source-id", "inha:inha-ee")["items"]
            # Reimporting this observation must not duplicate the three listings.
            run(db, "import-legacy", "inha", file, "--live-snapshot")
            assert len(rows) == len(run(db, "search", "--source-id", "inha:inha-ee")["items"]) == 3
            [scan] = out["scans"]
            cases[case] = {
                "persisted": len(rows),
                "verified_detail_titles": sum(
                    row["evidence"]["title"]["status"] == "VERIFIED" for row in rows
                ),
                "details_checked": scan["details_checked"],
                "status": scan["status"],
                "failure_code": scan["failure_code"],
            }
            if case == "observed":
                cases[case]["listings"] = [
                    {
                        "url": row["canonical_url"],
                        "title_status": row["evidence"]["title"]["status"],
                    }
                    for row in sorted(rows, key=lambda item: item["canonical_url"])
                ]
    return {
        "observed_at": snapshot["observed_at"],
        "capture_sha256": hashlib.sha256(original).hexdigest(),
        "upstream_health": json.loads(health.read_text()),
        "cases": cases,
    }


if __name__ == "__main__":
    options = argparse.ArgumentParser(description=__doc__)
    options.add_argument("foundation_captures", type=Path)
    options.add_argument("inha_capture", type=Path)
    options.add_argument("inha_health", type=Path)
    args = options.parse_args()
    with TemporaryDirectory() as tmp:
        result = {
            "product_files_sha256": {
                module.__name__: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
                for module in (factory, legacy, opportunities)
            },
            "hyupsung_rendered_html_replay": foundation(args.foundation_captures, Path(tmp)),
            "inha_connector_replay": inha(args.inha_capture, args.inha_health),
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
