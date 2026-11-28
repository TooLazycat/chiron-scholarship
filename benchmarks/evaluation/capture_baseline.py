"""Capture an offline v0.1 reference using the actual, hash-checked Inha/CHIRON sources."""

import argparse
import json
import platform
import statistics
import sys
from pathlib import Path
from time import perf_counter_ns

from corpus import PANELS, sha256, specimens

INHA_PARSER = "c5cb2583d47af0c3c7e1881102cfb4fb332b2d0d7ba3e56007a7ca63ca625e55"
CHIRON_ADAPTER = "4a8c59e71db6e2a260080ce47cf3271358e05758527deaeba323785e8d828d99"


def checked(root: Path, filename: str, expected: str) -> None:
    if sha256((root / filename).read_bytes().replace(b"\r\n", b"\n")) != expected:
        raise ValueError(f"Baseline source differs from pinned checkout: {filename}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inha", type=Path, required=True, help="Checkout at 3b8a35b")
    parser.add_argument("--chiron", type=Path, required=True, help="Checkout at 27aa957")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--panel", choices=PANELS, default="initial")
    args = parser.parse_args()
    checked(args.inha, "app/services/parser_utils.py", INHA_PARSER)
    checked(args.chiron, "src/chiron/collectors/legacy.py", CHIRON_ADAPTER)
    sys.path[:0] = [str(args.inha.resolve()), str((args.chiron / "src").resolve())]

    from app.services.parser_utils import date_context_text, extract_date_roles
    from bs4 import BeautifulSoup

    from chiron.collectors.legacy import _inha_date

    predictions = {}
    durations = []
    for sample in specimens(args.panel):
        markup = sample.markup
        started = perf_counter_ns()
        node = BeautifulSoup(markup, "lxml")
        context = date_context_text(node)
        roles = extract_date_roles(
            context, reference_year=sample.published_on.year if sample.published_on else None
        )
        deadline = roles.dates["deadline_at"]
        value, precision, locator, verified = _inha_date(
            deadline.isoformat() if deadline else None,
            "deadline_at",
            roles.evidence,
            True,
        )
        durations.append((perf_counter_ns() - started) / 1e6)
        quote = " ".join((locator or "").split())
        visible = " ".join(context.split())
        predictions[sample.id] = {
            "input_sha256": sha256(markup.encode()),
            "published_on": sample.published_on.isoformat() if sample.published_on else None,
            "value": value,
            "precision": precision,
            "status": ("VERIFIED" if verified else "PARTIAL") if value else None,
            "quote_matches_input": bool(quote and quote in visible),
        }
    captured = {
        "comparison": "Inha date_context_text + extract_date_roles, then CHIRON v0.1 _inha_date, applied offline to the same reconstructed markup",
        "chiron_commit": "27aa957",
        "inha_commit": "3b8a35b",
        "chiron_legacy_sha256": CHIRON_ADAPTER,
        "inha_parser_sha256": INHA_PARSER,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "per_specimen_calls": 1,
        "per_specimen_latency_ms": {
            "p50": round(statistics.median(durations), 4),
            "p95": round(statistics.quantiles(durations, n=100, method="inclusive")[94], 4),
        },
        "predictions": predictions,
    }
    args.output.write_text(
        json.dumps(captured, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
