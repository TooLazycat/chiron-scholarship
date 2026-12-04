"""Read each frozen engine's actual completeness boolean and ability to validate typed reference leaves."""

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit


def probe(engine, data):
    sys.path.insert(0, str(engine / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Record, Source, digest
    from chiron.eligibility import validate_rule

    by_case = {}
    for case in data["cases"]:
        url = case["official_url"]
        if case.get("attachments"):
            raise ValueError("Unexpected captured attachment in body-only protocol")
        source = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        record = Record(case["id"], url, case["title"], ("scholarship",), url)
        result = extract_detail(
            record, case["body"], source=source, content_type=case["content_type"]
        )
        by_case[case["id"]] = result.record.requirements_complete
    # This second pass checks the declared schema after predictions, with no
    # gold supplied to the extractor. A valid 'unparsed' wrapper is not typed coverage.
    supported = {}
    for serialized in data["typed_gold_leaves"]:
        try:
            validate_rule(json.loads(serialized))
        except ValueError:
            supported[serialized] = False
        else:
            supported[serialized] = True
    return {"complete": by_case, "admissible": supported}


if __name__ == "__main__":
    print(json.dumps(probe(Path(sys.argv[1]), json.load(sys.stdin))))
