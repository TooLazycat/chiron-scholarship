"""Produce a model-only input using source documents and neutral locations, without feature selection."""

import argparse
import base64
import json
import sys
from pathlib import Path

if __package__:
    from . import evaluate, metrics
else:
    import evaluate
    import metrics


def prepare(input_path):
    data, digest = evaluate.read_snapshot(input_path)
    metrics.validate_input(data)
    sys.path.insert(0, str(evaluate.ROOT / "src"))
    from chiron.collectors.attachments import parse_attachment

    notices = []
    for case in data["cases"]:
        # Preserve the complete original body; raw line numbers are deterministic even for HTML.
        item = {key: case[key] for key in ("id", "title", "official_url", "body")}
        item["content_type"] = case.get("content_type", "text/plain")
        item["body_locator"] = "text line N (one-based newline count in body)"
        item["attachments"] = []
        for a in case.get("attachments", []):
            doc = parse_attachment(
                base64.b64decode(a["bytes_b64"], validate=True), filename=a["filename"]
            )
            item["attachments"].append(
                {
                    "filename": a["filename"],
                    "url": a["url"],
                    "lines": [{"locator": line.locator, "text": line.text} for line in doc.lines],
                }
            )
        notices.append(item)
    return {
        "input_sha256": digest,
        "notices": notices,
        "synthetic_profiles": data["synthetic_profiles"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    packet = prepare(args.input)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(packet, output, ensure_ascii=False, indent=2)
        output.write("\n")
