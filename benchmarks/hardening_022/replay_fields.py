"""Measure field extraction on five separately transcribed official text excerpts."""

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
EXCERPT_SHA256 = "44860af3660814d6b39953b5598b50081cb1e534c61ccd68800bff167d235a40"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(engine_root):
    # Load the requested engine before the candidate's measurement code. The package
    # import path is fixed here even when replaying a separate baseline checkout.
    source_root = engine_root.resolve() / "src"
    sys.path.insert(0, str(source_root))
    sys.path.insert(0, str(ROOT))
    from chiron.collectors.extraction import extract_detail
    from chiron.collectors.network import Page
    from chiron.core import Record, Source

    if Path(extract_detail.__code__.co_filename).resolve() != (
        source_root / "chiron/collectors/extraction.py"
    ):
        raise RuntimeError("Selected extraction engine differs from the imported module")
    from benchmarks.hardening_022.verify_collection import (
        PANEL_LOCKS,
        field_scores,
        load_panel,
        summarize_fields,
    )

    inputs = (HERE / "field_excerpts.json").read_bytes()
    if sha(inputs) != EXCERPT_SHA256:
        raise ValueError("Frozen visible-text excerpt file changed")
    observations = json.loads(inputs)["rows"]
    predictions = {}
    for observation in observations:
        url = observation["url"]
        if url in predictions:
            raise ValueError("Duplicate source observation")
        title = observation["title"]
        text = "\n".join((title, *observation["lines"]))
        page = Page(url, text, "text/plain")
        record = Record(observation["key"], url, title)
        source = Source(
            "visible-text", "Official public notice", "external", url, "text", official=True
        )
        published = observation["publication_date"]
        result = extract_detail(
            record,
            text,
            source=source,
            page_url=url,
            content_type=page.media_type,
            reference_date=date.fromisoformat(published) if published else None,
        )
        if not result.identity_confirmed or not result.parsed:
            raise ValueError("Text projection did not enter the field extraction stage")
        predictions[url] = (record.key, page, result.record)

    # Gold is read only after every prediction is materialized.
    gold = load_panel("independent")
    if len(gold) != len(predictions) or {g["detail_url"] for g in gold} != set(predictions):
        raise ValueError("Reference and measured bulletin identities differ")
    receipts = []
    for g in gold:
        key, page, extracted = predictions[g["detail_url"]]
        receipts.append(
            {
                "school": g["school"],
                "record_key": key,
                "excerpt_sha256": sha(page.html.encode()),
                "fields": field_scores(g, extracted, page),
            }
        )
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=engine_root,
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=10,
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain", "--", "src/chiron"],
        cwd=engine_root,
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=10,
    ).stdout.strip()
    return {
        "schema_version": 1,
        "method": "offline_rendered_text_projection",
        "measured_at": datetime.now(UTC).isoformat(),
        "engine_commit": revision,
        "working_engine_changes": bool(dirty),
        "extraction_py_sha256": sha((source_root / "chiron/collectors/extraction.py").read_bytes()),
        "panel_sha256": PANEL_LOCKS["independent"][1],
        "excerpts_sha256": EXCERPT_SHA256,
        "os": platform.system(),
        "architecture": platform.machine(),
        "python": platform.python_version(),
        "metrics": summarize_fields([item["fields"] for item in receipts]),
        "observations": receipts,
        "scope": "Five human-identified text/plain bulletin excerpts. The listing title and surfaced text are inputs. No discovery, original HTML layout, TLS, robots, database, MCP, or source-wide recall is tested.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine-root", type=Path, default=ROOT, help="Checked-out CHIRON source")
    parser.add_argument("--output", type=Path, help="JSON report, defaults to stdout")
    args = parser.parse_args()
    content = json.dumps(run(args.engine_root), ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(content, encoding="utf-8")
    else:
        print(content, end="")


if __name__ == "__main__":
    main()
