"""Prepare local-only development input from contact-redacted Inha connector envelopes."""

import argparse
import json
import os
from pathlib import Path

if __package__:
    from .evaluate import read
else:
    from evaluate import read

MANIFEST = Path(__file__).with_name("development-observations.rc3.json")


def prepare(captures, manifest):
    references = {
        n["id"]: n for n in manifest["notices"] if n["provenance"]["method"] == "inha_mcp_detail"
    }
    keys = {c["id"] for c in captures}
    if len(keys) != len(captures) or keys != references.keys() or not keys:
        raise ValueError("Provide every distinct development notice in the Inha reference panel")
    inputs, labels = [], []
    for c in captures:
        ref = references[c["id"]]
        if (c["official_url"], c["title"]) != (ref["url"], ref["title"]):
            raise ValueError("Notice ID, title and URL must agree with the reference capture")
        if not c["body"].strip():
            raise ValueError("Missing public connector body")
        # The connector supplies title separately. Preserve the received body's line breaks.
        inputs.append(
            {k: c[k] for k in ("id", "official_url", "title")}
            | {
                "body": c["title"] + "\n" + c["body"],
                "content_type": "text/plain",
            }
        )
        fields = {
            k: {name: field[name] for name in ("value", "quote", "locator")}
            for k, field in ref["fields"].items()
        }
        labels.append(
            {"id": c["id"], "official_url": c["official_url"], "fields": fields, "decisions": {}}
        )
    return {"cases": inputs, "synthetic_profiles": {}}, {
        "schema": "chiron.scholarship-gold/1",
        "partition": "development",
        "cases": labels,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--captures", type=Path, required=True)
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="New private directory outside the checkout"
    )
    args = parser.parse_args()
    directory = args.output_dir.resolve()
    if directory.is_relative_to(Path(__file__).resolve().parents[2]):
        parser.error("Keep captured public text and local predictions outside the checkout")
    inputs, labels = prepare(read(args.captures), read(MANIFEST))
    directory.mkdir(mode=0o700)
    for name, doc in (("input.json", inputs), ("gold.json", labels)):
        with open(
            directory / name, "x", encoding="utf-8", opener=lambda p, f: os.open(p, f, 0o600)
        ) as f:
            json.dump(doc, f, ensure_ascii=False, indent=2)
            f.write("\n")


if __name__ == "__main__":
    main()
