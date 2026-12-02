"""Offline CSS controls with a hand-supplied selector; no site access or installation."""

import argparse
import json
import platform
import sys
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "prebuilder-oss/collection"))
from compare import installation  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("backend", choices=("Scrapy", "scrapling"))
    parser.add_argument("capture_dir", type=Path)
    args = parser.parse_args()
    dist = installation(args.backend)
    assert dist["status"] == "LOCALLY_VERIFIED"
    if args.backend == "Scrapy":
        from scrapy.http import HtmlResponse

        def select(url, data):
            response = HtmlResponse(url, body=data, encoding="utf-8")
            return [(a.attrib["href"], a.xpath("string(.)").get()) for a in response.css(css)]
    else:
        from scrapling import Selector

        def select(url, data):
            page = Selector(data.decode(), url=url, adaptive=False, huge_tree=False)
            return [(a.attrib["href"], a.get_all_text()) for a in page.css(css)]

    css = ".board_body > li > .inner > .subject > a"
    inputs = json.loads((HERE / "inputs.json").read_bytes())
    scores = {}
    for key in ("board", "scholarship2", "notice", "notice2"):
        raw = (args.capture_dir / f"chiron033-heldout-history-{key}.html").read_bytes()
        expected = inputs[key]
        assert sha256(raw).hexdigest() == expected["decoded_file_sha256"]
        times = []
        for _ in range(7):
            start = perf_counter()
            rows = select(expected["url"], raw)
            times.append((perf_counter() - start) * 1000)
        observed = {(u, sha256(" ".join(t.split()).encode()).hexdigest()) for u, t in rows}
        correct = observed.intersection(map(tuple, expected["rows"]))
        scores[key] = {
            "exact": len(correct),
            "returned": len(rows),
            "expected": len(expected["rows"]),
            "median_ms": round(median(times), 3),
        }
    print(
        json.dumps(
            {
                "distribution": dist,
                "python": platform.python_version(),
                "kind": "operator-supplied CSS, connector HTML replay",
                "selector": css,
                "scores": scores,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
