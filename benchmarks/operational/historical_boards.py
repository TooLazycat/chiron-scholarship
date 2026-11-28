"""Replay the two earlier official board-link panels in isolated released and candidate engines."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks/evaluation"))
import board_rules  # noqa: E402

PANELS = {
    "board_holdouts.json": "board_rule_results.json",
    "board_confirmation.json": "board_confirmation_results.json",
}


def compare(previous):
    comparisons = {}
    for corpus_name, prior_report in PANELS.items():
        path = ROOT / "benchmarks/fieldwork" / corpus_name
        old = ROOT / "benchmarks/evaluation" / prior_report
        expected_sha = json.loads(old.read_bytes())["corpus_sha256"]
        corpus = board_rules.load_corpus(path, expected_sha)
        result = {
            "corpus_sha256": expected_sha,
            "observed_schools": [row["school"] for row in corpus["boards"]],
        }
        for label, tree in (("released", previous), ("candidate", ROOT)):
            rows = board_rules.subprocess_worker("v020", tree, path, expected_sha)
            measured = board_rules.merged(rows, corpus["boards"])
            result[label] = {
                key: measured[key] for key in ("package_version", "engine_module_sha256", "summary")
            }
        comparisons[corpus_name] = result
    return {
        "mode": "offline_replay_of_historical_ordered_anchors",
        "network_requests": 0,
        "raw_html": False,
        "description": "The school, title, link and captured navigation projections were known before this release. Operator-labelled rule extraction and an actual two-page traversal are scored separately.",
        "panels": comparisons,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path")
    reports = compare(args.prior.resolve())
    args.output.write_text(
        json.dumps(reports, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    for name, panel in reports["panels"].items():
        print(
            name,
            [
                (
                    label,
                    panel[label]["summary"]["universities_passing_holdout"],
                    panel[label]["summary"]["walk_reached_holdout"],
                )
                for label in ("released", "candidate")
            ],
        )
