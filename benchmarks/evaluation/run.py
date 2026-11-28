"""Evaluate frozen Korean application deadlines independently of acquisition and training."""

import argparse
import json
import platform
import statistics
import sys
from collections import Counter
from pathlib import Path
from time import perf_counter_ns
from urllib.parse import urlsplit

from corpus import DIRECTORY, HASHES, PANELS, reference, score, sha256, specimens

sys.path.insert(0, str(DIRECTORY.parents[1] / "src"))

from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.core import Record, Source  # noqa: E402


def evaluate(baseline_path: Path, panel: str = "initial"):
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    measured = {}
    elapsed_ms = []
    samples = specimens(panel)
    for sample in samples:
        body = sample.markup
        baseline_hash = baseline["predictions"][sample.id]["input_sha256"]
        baseline_date = baseline["predictions"][sample.id].get("published_on")
        publication_date = sample.published_on.isoformat() if sample.published_on else None
        if publication_date != baseline_date or sha256(body.encode()) != baseline_hash:
            raise ValueError(f"v0.1 and candidate inputs differ for {sample.id}")
        host = urlsplit(sample.url).hostname
        site = Source(
            "eval:" + sample.id, host, "external", sample.url, "evaluation", official=True
        )
        record = Record(sample.id, sample.url, sample.display_title, official_url=sample.url)
        started = perf_counter_ns()
        result = extract_detail(
            record, body, source=site, page_url=sample.url, reference_date=sample.published_on
        )
        elapsed_ms.append((perf_counter_ns() - started) / 1e6)
        evidence = result.record.evidence.get("deadline_at")
        quote = " ".join((getattr(evidence, "quote", None) or "").split())
        visible = " ".join(" ".join(sample.passages).split())
        measured[sample.id] = {
            "value": evidence.value if evidence else None,
            "precision": evidence.precision if evidence else None,
            "status": evidence.status.value if evidence else None,
            "quote_matches_input": bool(
                quote
                and quote in visible
                and evidence.url == sample.url
                and evidence.content_sha256 == sha256(body.encode())
            ),
        }
    gold = reference(panel)
    strata = {}
    differences = {}
    for stratum in sorted({s.stratum for s in samples}):
        labels = {s.id: gold[s.id] for s in samples if s.stratum == stratum}
        entry = {"reference_kinds": dict(Counter(x["kind"] for x in labels.values()))}
        for name, predictions in [
            ("v0.1_inha_bridge", baseline["predictions"]),
            ("v0.2_detail", measured),
        ]:
            metrics, misses = score({key: predictions[key] for key in labels}, labels)
            entry[name] = metrics
            differences[stratum + "/" + name] = misses
        strata[stratum] = entry
    return {
        "panel": panel,
        "extractor_sha256": sha256(
            (DIRECTORY.parents[1] / "src/chiron/collectors/extraction.py").read_bytes()
        ),
        "observed_date_kst": "2026-11-28",
        "mode": "offline_reconstructed_field_spans",
        "human_reviewed": 0,
        "strata_are_separate": True,
        "input_digests": HASHES,
        "runtime_network_requests": 0,
        "runtime_llm_calls": 0,
        "runtime_paid_api_krw": 0,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "candidate_latency_ms": {
            "n": len(elapsed_ms),
            "per_specimen_calls": 1,
            "p50": round(statistics.median(elapsed_ms), 4),
            "p95": round(statistics.quantiles(elapsed_ms, n=100, method="inclusive")[94], 4),
        },
        "baseline_latency_ms": baseline["per_specimen_latency_ms"],
        "baseline_python": baseline["python"],
        "strata": strata,
        "errors_by_record": differences,
        "candidate_predictions": measured,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", choices=PANELS, default="initial")
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--output", type=Path, help="Write JSON; otherwise print the scores")
    args = parser.parse_args()
    filename = (
        "baseline_v010.json" if args.panel == "initial" else f"baseline_v010_{args.panel}.json"
    )
    result = evaluate(args.baseline or DIRECTORY / filename, args.panel)
    if args.output:
        args.output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    else:
        print(json.dumps(result["strata"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
