#!/usr/bin/env python3
"""Predict from public input, then score independently supplied gold in a separate command."""

import argparse
import base64
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]


def read(path):
    if path.stat().st_size > 16_000_000:
        raise ValueError("Evaluation file exceeds guard")
    return json.loads(path.read_text(encoding="utf-8"))


def predict(data, root):
    sys.path.insert(0, str(root / "src"))
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.extraction import extract_attachment, extract_detail
    from chiron.core import ChironError, Record, Source, digest
    from chiron.matching import eligibility

    start = time.monotonic()
    output = {}
    for case in data["cases"]:
        key, url, title = (case[name] for name in ("id", "official_url", "title"))
        source = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        record = Record(key, url, title, ("scholarship",), url)
        raw = case["body"]
        content_type = case.get("content_type", "text/plain")
        item = extract_detail(record, raw, source=source, content_type=content_type)
        result, notices = item.record, list(item.warnings)
        # Captured attachment bytes are optional; no URLs or paths are dereferenced here.
        if case.get("attachments"):
            for attachment in case["attachments"]:
                try:
                    payload = parse_attachment(
                        base64.b64decode(attachment["bytes_b64"], validate=True),
                        filename=attachment["filename"],
                    )
                    after = extract_attachment(
                        result, payload, url=attachment["url"], source=source
                    )
                    result = after.record
                    notices.extend(after.warnings)
                except (ChironError, ValueError, OSError) as error:
                    notices.append(
                        error.code if isinstance(error, ChironError) else "ATTACHMENT_FAILED"
                    )
        fields = result.storage()["evidence"]
        decisions = {}
        for name, profile in data.get("synthetic_profiles", {}).items():
            answer = eligibility(
                {
                    "evidence": fields,
                    "requirements": result.storage()["requirements"],
                    "requirements_complete": result.requirements_complete,
                },
                profile,
            )
            decisions[name] = answer.get(
                "decision",
                {
                    "eligible": "ELIGIBLE",
                    "ineligible": "INELIGIBLE",
                    "needs_review": "NEEDS_VERIFICATION",
                }[answer["status"]],
            )
        output[key] = {
            "official_url": url,
            "fields": fields,
            "decisions": decisions,
            "identity_confirmed": item.identity_confirmed,
            "warnings": notices,
            "attachments": {item["url"]: item["filename"] for item in case.get("attachments", [])},
        }
    return {
        "schema": "chiron.scholarship-predictions/1",
        "mode": "captured_body_replay",
        "model_calls": 0,
        "elapsed_seconds": round(time.monotonic() - start, 6),
        "engine_revision": subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"], text=True
        ).strip(),
        "working_engine_changes": bool(
            subprocess.check_output(
                ["git", "-C", str(root), "status", "--porcelain", "--", "src/chiron"],
                text=True,
            )
        ),
        "records": output,
    }


def _comparable(value):
    if isinstance(value, str):
        try:
            payload = json.loads(value)
            if isinstance(payload, dict):
                return payload
        except ValueError:
            pass
    return value


def score(prediction, gold):
    fields = {}
    counts = Counter()
    for case in gold["cases"]:
        record = prediction["records"].get(case["id"], {})
        if record and record["official_url"] != case["official_url"]:
            raise ValueError("Evaluated notice URL differs from the predeclared reference")
        for key, wanted in case["fields"].items():
            predicted = record.get("fields", {}).get(key, {})
            value = predicted.get("value")
            totals = fields.setdefault(key, Counter())
            totals["applicable"] += wanted is not None
            totals["returned"] += value is not None
            if value is not None:
                totals["correct"] += wanted is not None and _comparable(value) == wanted["value"]
                totals["applicable_returned"] += wanted is not None
                if wanted is not None:
                    url = predicted.get("url")
                    matching_source = (
                        record.get("attachments", {}).get(url) == wanted["attachment"]
                        if "attachment" in wanted
                        else url == case["official_url"]
                    )
                    totals["matching_evidence"] += (
                        matching_source
                        and predicted.get("quote") == wanted["quote"]
                        and predicted.get("locator") == wanted["locator"]
                    )
        for name, wanted in case["decisions"].items():
            given = record.get("decisions", {}).get(name)
            counts["cases"] += 1
            counts["correct"] += given == wanted
            counts["false_eligible"] += given == "ELIGIBLE" and wanted == "INELIGIBLE"
            counts["eligible_expected"] += wanted == "ELIGIBLE"
            counts["eligible_missed"] += wanted == "ELIGIBLE" and given != wanted
    return {
        "schema": "chiron.scholarship-score/1",
        "partition": gold["partition"],
        "notice_count": len(gold["cases"]),
        "fields": fields,
        "eligibility": counts,
        "discovery_rate": None,
        "scope": prediction["mode"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(required=True, dest="command")
    run = commands.add_parser("predict")
    run.add_argument("--input", type=Path, required=True)
    run.add_argument("--engine-root", type=Path, default=ROOT)
    grade = commands.add_parser("score")
    grade.add_argument("--predictions", type=Path, required=True)
    grade.add_argument("--gold", type=Path, required=True)
    for command in (run, grade):
        command.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    if options.command == "predict":
        result = predict(read(options.input), options.engine_root)
        result["input_sha256"] = hashlib.sha256(options.input.read_bytes()).hexdigest()
    else:
        from jsonschema import Draft202012Validator

        gold = read(options.gold)
        Draft202012Validator(read(Path(__file__).with_name("gold.schema.json"))).validate(gold)
        result = score(read(options.predictions), gold)
    with options.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
