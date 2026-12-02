"""Pair versioned predictions on identical inputs and labels; omit unexecuted pairs from accuracy."""

import argparse
import hashlib
import json
import re
from pathlib import Path


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def regression_check(cases, changes, before, after):
    if before["model_mode"] == "replay" and before["replay_sha256"] != after["replay_sha256"]:
        raise ValueError("Algorithm regression checks need identical recorded responses")
    outcomes = {case: outcome for outcome, keys in changes.items() for case in keys}
    algorithms = {}
    lost = []
    unattributed = []
    for key, item in cases.items():
        outcome = outcomes[key]
        lost_observation = (
            outcome == "not_compared" and before["cases"][key]["status"] == "observed"
        )
        if lost_observation:
            lost.append(key)
        if "algorithm" not in item:
            unattributed.append(key)
            continue
        algorithm = item["algorithm"]
        if not isinstance(algorithm, str) or not algorithm.strip():
            raise ValueError("Expected a nonempty algorithm name in the fixed input")
        group = algorithms.setdefault(
            algorithm, {"paired": 0, "fixed": [], "regressed": [], "coverage_lost": []}
        )
        group["paired"] += outcome != "not_compared"
        if outcome in {"fixed", "regressed"}:
            group[outcome].append(key)
        if lost_observation:
            group["coverage_lost"].append(key)
    comparable = len(cases) - len(changes["not_compared"])
    unmeasured = [name for name, group in algorithms.items() if not group["paired"]]
    return {
        "passed": bool(algorithms) and not (unmeasured or changes["regressed"] or lost),
        "comparable_cases": comparable,
        "coverage_lost": lost,
        "unmeasured_algorithms": unmeasured,
        "model_mode": before["model_mode"],
        "by_algorithm": algorithms,
        "unattributed": unattributed,
    }


def compare(inputs, labels, before, after, *, check_regressions=False):
    cases = inputs["cases"]
    if not cases or cases.keys() != labels.keys():
        raise ValueError("Every case needs one input and one reference answer")
    for run in (before, after):
        if (
            run["inputs_sha256"] != fingerprint(inputs)
            or run["cases"].keys() != cases.keys()
            or not re.fullmatch(r"[0-9a-f]{40}", run["product_commit"])
            or not re.fullmatch(r"[0-9a-f]{64}", run["harness_sha256"])
            or run["model_mode"] not in {"none", "live", "replay", "synthetic"}
        ):
            raise ValueError("Incomplete run or incompatible evaluation panel")
        if run["model_mode"] in {"live", "replay"}:
            metadata = run.get("model_metadata")
            if (
                not isinstance(metadata, dict)
                or not isinstance(metadata.get("model"), str)
                or not metadata["model"].strip()
                or not isinstance(metadata.get("version"), str)
                or not metadata["version"].strip()
                or not isinstance(metadata.get("parameters"), dict)
                or not metadata["parameters"]
            ):
                raise ValueError("Live or replay evaluation needs model identity and settings")
            if run["model_mode"] == "replay" and not re.fullmatch(
                r"[0-9a-f]{64}", str(run.get("replay_sha256", ""))
            ):
                raise ValueError("Replay evaluation needs a recorded response fingerprint")
    for field in ("harness_sha256", "model_mode", "settings", "environment"):
        if fingerprint(before[field]) != fingerprint(after[field]):
            raise ValueError(f"Unpaired {field}")
    if before["model_mode"] in {"live", "replay"} and fingerprint(
        before["model_metadata"]
    ) != fingerprint(after["model_metadata"]):
        raise ValueError("Unpaired model metadata")
    changes = {
        "fixed": [],
        "regressed": [],
        "both_correct": [],
        "both_wrong": [],
        "not_compared": [],
    }
    by_scope = {}
    for key, item in cases.items():
        left, right = (run["cases"][key] for run in (before, after))
        scope = by_scope.setdefault(
            item["scope"], {"pairs": 0, "before_correct": 0, "after_correct": 0}
        )
        for observation in (left, right):
            if observation.get("status") not in {"observed", "not_run"}:
                raise ValueError("Unknown observation status")
            if observation["status"] == "observed" and "value" not in observation:
                raise ValueError("Missing observation")
        if left["status"] != "observed" or right["status"] != "observed":
            changes["not_compared"].append(key)
            continue
        expected = fingerprint(labels[key])
        a, b = (fingerprint(obs["value"]) == expected for obs in (left, right))
        scope["pairs"] += 1
        scope["before_correct"] += a
        scope["after_correct"] += b
        bucket = ("both_correct" if a else "fixed") if b else ("regressed" if a else "both_wrong")
        changes[bucket].append(key)
    result = {
        "schema": "chiron.paired-evaluation/1",
        "inputs_sha256": fingerprint(inputs),
        "gold_sha256": fingerprint(labels),
        "runs": [{k: v for k, v in data.items() if k != "cases"} for data in (before, after)],
        "run_sha256": [fingerprint(r) for r in (before, after)],
        "changes": changes,
        "by_scope": by_scope,
    }
    if check_regressions:
        result["regression_check"] = regression_check(cases, changes, before, after)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "gold", "before", "after"):
        parser.add_argument(name, type=Path)
    parser.add_argument(
        "--check-regressions",
        action="store_true",
        help="Require measured pairs, no regressed cases and no lost observations",
    )
    args = parser.parse_args()

    def load(path):
        def unique(pairs):
            result = dict(pairs)
            if len(pairs) != len(result):
                raise ValueError("Repeated JSON key")
            return result

        return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)

    result = compare(
        *(load(path) for path in (args.inputs, args.gold, args.before, args.after)),
        check_regressions=args.check_regressions,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return int(args.check_regressions and not result["regression_check"]["passed"])


if __name__ == "__main__":
    raise SystemExit(main())
