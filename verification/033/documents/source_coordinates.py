"""Score the baseline or candidate parser on the same fixed native-format table fixtures."""

import hashlib
import json
import os
import platform
import resource
import sys
import time
from html.parser import HTMLParser
from pathlib import Path

import chiron.collectors.extraction as extraction
import chiron.collectors.office_rows as office_rows
from tests import test_document_coordinates as panel
from tests.test_document_structure_rc6 import article


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class TableFingerprint(HTMLParser):
    """Ignore layout whitespace in the published code snippet, retain elements and attributes."""

    def __init__(self):
        super().__init__()
        self.tokens = []

    def handle_starttag(self, tag, attrs):
        self.tokens.append(("start", tag, sorted(attrs)))

    def handle_endtag(self, tag):
        self.tokens.append(("end", tag))

    def handle_data(self, data):
        if data.strip():
            self.tokens.append(("text", data.strip()))


def public_table(snippet):
    html = snippet.read_text(encoding="utf-8")
    fingerprint = TableFingerprint()
    fingerprint.feed(html)
    expected_columns = [
        (1, 2, 3),
        (1, 2, 3, 4, 5),
        (2, 3, 4, 5),
        (2, 3, 4, 5),
        (1, 2, 3, 4, 5),
        (2, 3, 4, 5),
    ]
    expected = [[f"R{r}C{c}" for c in columns] for r, columns in enumerate(expected_columns, 1)]
    observed = panel.addresses([b for b in article(html).document.blocks if b.kind == "table_row"])
    return {
        "source": "https://www.w3.org/WAI/tutorials/tables/irregular/",
        "snippet_caption": "Poster availability",
        "markup_token_sha256": hashlib.sha256(json.dumps(fingerprint.tokens).encode()).hexdigest(),
        "observed": observed,
        "expected": expected,
        "correct_source_cells": sum(
            a == b
            for left, right in zip(expected, observed, strict=True)
            for a, b in zip(left, right, strict=True)
        ),
        "total_source_cells": sum(map(len, expected)),
    }


def run(snippet):
    cases = {}
    started = time.perf_counter()
    for name, (reader, markup, expected) in panel.CASES.items():
        observed = panel.addresses(reader(markup))
        cases[name] = {
            "input_sha256": hashlib.sha256(markup.encode()).hexdigest(),
            "observed": observed,
            "expected": expected,
            "correct": observed == expected,
        }
    return {
        "panel_sha256": digest(panel.__file__),
        "source_commit": os.environ["CHIRON_BASE_COMMIT"],
        "source_tree": os.environ["CHIRON_TREE_STATE"],
        "reader_sha256": {
            Path(mod.__file__).name: digest(mod.__file__) for mod in (extraction, office_rows)
        },
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "elapsed_ms": round(1000 * (time.perf_counter() - started), 2),
        "peak_rss_native": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "cases": cases,
        "public_transfer": public_table(snippet),
        "whole_table_exact": sum(case["correct"] for case in cases.values()),
        "total": len(cases),
    }


if __name__ == "__main__":
    result = run(Path(sys.argv[1]))
    with Path(sys.argv[2]).open("x", encoding="utf-8") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
