"""Replay the frozen RC3 development panel. Print counts and public IDs without transcripts."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

from evaluate import predict
from metrics import canonical

ROOT = Path(__file__).resolve().parents[2]
PANEL = Path(__file__).with_name("development-observations.rc3.json")
RECEIPT = ROOT / "verification/v030rc3/scholarship/product/inha-connector.replay.json"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wire(engine, capture, metadata=None):
    args = [
        sys.executable,
        str(Path(__file__).with_name("verify_observation_storage.py")),
        "--engine-root",
        str(engine),
        "--input",
        str(capture),
    ]
    if metadata:
        args.extend(["--date-metadata", str(metadata)])
    return json.loads(subprocess.check_output(args))


def endpoints(receipt):
    return {
        row["id"]: row for row in receipt["calendar_observations"] if row["field"] == "deadline_at"
    }


def deadline(observation, expected):
    if not observation:
        return {"status": "MISSING", "value": None, "matches_reference": None}
    return {
        "status": observation["status"],
        "value": observation["value"],
        "precision": observation["precision"],
        "matches_reference": (
            canonical(observation["value"], "deadline_at") == canonical(expected, "deadline_at")
            if observation["status"] != "CONFLICT"
            else None
        ),
    }


def eligibility(case, fields, ref):
    excerpt = fields.get("eligibility")
    if not excerpt:
        return {"returned": False}
    raw = case["body"].splitlines()
    match = re.fullmatch(r"text line (\d+), normalized chars (\d+):(\d+)", excerpt["locator"])
    anchored = False
    if match and 1 <= int(match[1]) <= len(raw):
        anchored = raw[int(match[1]) - 1][int(match[2]) : int(match[3])] == excerpt["quote"]
    return {
        "returned": True,
        "strict_value_match": excerpt["value"] == ref["value"],
        "reference_quote_in_value": ref["quote"] in excerpt["value"],
        "returned_value_literal_in_source": excerpt["value"] in case["body"],
        "bound_to_source_span": (
            anchored
            and excerpt["url"] == case["official_url"]
            and excerpt["content_sha256"] == hashlib.sha256(case["body"].encode()).hexdigest()
        ),
        "returned_characters": len(excerpt["value"]),
        "reference_characters": len(ref["value"]),
    }


def measure(capture, metadata, baseline):
    old = json.loads(RECEIPT.read_bytes())
    before = old["storage_and_protocol"]["rc3_with_upstream"]
    if digest(capture) != old["input_sha256"] or digest(metadata) != before["metadata_sha256"]:
        raise ValueError("Input and metadata must be the exact development capture from RC3.")
    inputs = json.loads(capture.read_bytes())
    refs = {
        x["id"]: x
        for x in json.loads(PANEL.read_bytes())["notices"]
        if x["provenance"]["method"] == "inha_mcp_detail"
    }
    replay = wire(baseline, capture, metadata)
    if endpoints(before) != endpoints(replay):
        raise ValueError("RC3 checkout does not reproduce original calendar observations.")
    current = wire(ROOT, capture, metadata)
    body_only = wire(ROOT, capture)
    text_extract = predict(inputs, ROOT)["records"]
    rows = []
    for case in inputs["cases"]:
        key = case["id"]
        ref = refs[key]["fields"]
        rows.append(
            {
                "id": key,
                "official_url": case["official_url"],
                "reference_deadline": ref["deadline_at"]["value"],
                "rc3": deadline(endpoints(before).get(key), ref["deadline_at"]["value"]),
                "candidate": deadline(endpoints(current).get(key), ref["deadline_at"]["value"]),
                "body_only": deadline(endpoints(body_only).get(key), ref["deadline_at"]["value"]),
                "eligibility": eligibility(case, text_extract[key]["fields"], ref["eligibility"]),
            }
        )
    summary = {}
    for arm in ("rc3", "candidate", "body_only"):
        measured = [
            r[arm]["matches_reference"] for r in rows if r[arm]["matches_reference"] is not None
        ]
        summary[arm] = {
            "applicable": len(rows),
            "uncontested": len(measured),
            "correct": sum(measured),
        }
    snippets = [r["eligibility"] for r in rows if r["eligibility"]["returned"]]
    return {
        "schema": "chiron.inha-development-audit/1",
        "partition": "development",
        "provenance": "Replay of official notice bodies received through the Inha MCP connector",
        "observation_time": json.loads(PANEL.read_bytes())["observed_at"],
        "source_sha256": {
            str(p.relative_to(ROOT)): digest(p)
            for p in (
                ROOT / "src/chiron/collectors/connector_sections.py",
                ROOT / "src/chiron/collectors/extraction.py",
                ROOT / "src/chiron/collectors/legacy.py",
            )
        },
        "input_sha256": digest(capture),
        "metadata_sha256": digest(metadata),
        "rc3_receipt_sha256": digest(RECEIPT),
        "rc3_deadline_observations_reproduced": True,
        "baseline_revision": replay["engine_revision"],
        "deadline": summary,
        "eligibility": {
            "applicable": len(rows),
            "returned": len(snippets),
            **{
                k: sum(x[k] for x in snippets)
                for k in (
                    "strict_value_match",
                    "reference_quote_in_value",
                    "returned_value_literal_in_source",
                    "bound_to_source_span",
                )
            },
            "complete_requirements_gold": 0,
            "structured_tree_gold": 0,
            "profile_decision_gold": 0,
            "corresponding_accuracies": None,
        },
        "protocol": {
            k: current[k]
            for k in (
                "public_tools_listed",
                "public_records_found",
                "sqlite_matches_stdio_evidence",
                "fields_by_status",
                "calendar_conflicts",
            )
        },
        "rows": rows,
        "attachment_bytes": 0,
        "direct_https_requests": 0,
        "model_calls": 0,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--date-metadata", type=Path, required=True)
    parser.add_argument("--rc3-checkout", type=Path, required=True)
    opts = parser.parse_args()
    print(
        json.dumps(
            measure(opts.input, opts.date_metadata, opts.rc3_checkout.resolve()),
            ensure_ascii=False,
            indent=2,
        )
    )
