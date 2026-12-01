"""Freeze the same public excerpts, attachment text and citation coordinates for two model arms."""

import argparse
import base64
import json
import sys
from pathlib import Path

from evaluate import ROOT, predict, read_snapshot


def prepare(path):
    data, digest = read_snapshot(path)
    rules = predict(data, ROOT, emit_tasks=True)
    from chiron.collectors.attachments import parse_attachment

    notices = []
    for case in data["cases"]:
        record = rules["records"][case["id"]]
        task = record["extraction_task"]
        attachments = []
        for item in case.get("attachments", []):
            doc = parse_attachment(
                base64.b64decode(item["bytes_b64"], validate=True), filename=item["filename"]
            )
            attachments.append(
                {
                    "filename": item["filename"],
                    "url": item["url"],
                    "lines": [{"locator": line.locator, "text": line.text} for line in doc.lines],
                }
            )
        notices.append(
            {
                **{name: case[name] for name in ("id", "title", "official_url", "body")},
                "attachments": attachments,
                "task_sha256": task["task_sha256"],
                "segments": [
                    {
                        key: seg[key]
                        for key in ("segment_id", "quote", "locator", "url", "role", "program")
                    }
                    for seg in task["segments"]
                ],
            }
        )
    return {
        "input_sha256": digest,
        "notices": notices,
        "synthetic_profiles": data["synthetic_profiles"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    args = parser.parse_args()
    json.dump(prepare(args.input), sys.stdout, ensure_ascii=False, indent=2)
    print()
