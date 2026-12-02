"""Measure stock attachment and feed behavior from the specified CHIRON source checkout."""

import base64
import hashlib
import json
import resource
import sys
from pathlib import Path
from time import perf_counter

# Called by verify.py with the frozen source extracted into a new temporary directory.
sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "src"))
from chiron.collectors.attachments import parse_attachment  # noqa: E402
from chiron.collectors.formats import _xml  # noqa: E402
from chiron.collectors.network import Page  # noqa: E402
from chiron.core import ChironError  # noqa: E402


def probe(case):
    data = base64.b64decode(case["body"], validate=True)
    if hashlib.sha256(data).hexdigest() != case["sha256"]:
        raise ValueError("Frozen panel mismatch")
    try:
        if case["kind"] == "pdf":
            observed = [line.text for line in parse_attachment(data, filename="input.pdf").lines]
        else:
            root = _xml(Page("https://example.org/feed", data.decode(), "application/xml"))
            observed = [
                "".join(n.itertext()) for n in root.iter() if n.tag.rpartition("}")[2] == "title"
            ]
    except ChironError as error:
        observed = "REJECTED" if error.code == "INVALID_RESPONSE" else error.code
    return {
        "name": case["name"],
        "sha256": case["sha256"],
        "observed": observed,
        "passed": observed == case["expected"],
    }


if __name__ == "__main__":
    start = perf_counter()
    results = [probe(c) for c in json.load(sys.stdin)]
    factor = 1 if sys.platform == "darwin" else 1024
    print(
        json.dumps(
            {
                "cases": results,
                "wall_seconds": round(perf_counter() - start, 6),
                "parent_peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
                * factor,
                "largest_child_peak_rss_bytes": resource.getrusage(
                    resource.RUSAGE_CHILDREN
                ).ru_maxrss
                * factor,
            }
        )
    )
