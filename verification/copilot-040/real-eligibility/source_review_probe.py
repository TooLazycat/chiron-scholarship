"""Reproduce the supplementary source-pointer exercise from frozen public development inputs."""

import argparse
import hashlib
import json
from pathlib import Path

from chiron.condition_inspection import inspect_conditions

HERE = Path(__file__).parent
TARGETS_SHA256 = "84237319023a41f416b4d8db4cd33e062bb48315df266f73fd41bd89cb3663c1"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def run(input_path):
    spec_bytes = (HERE / "source-review-targets.json").read_bytes()
    if sha(spec_bytes) != TARGETS_SHA256:
        raise ValueError("Source review targets changed")
    spec = json.loads(spec_bytes)
    raw = input_path.read_bytes()
    if sha(raw) != spec["input_sha256"]:
        raise ValueError("Expected the original public development inputs")
    cases = {case["id"]: case for case in json.loads(raw)["cases"]}
    if set(cases) != {target[0] for target in spec["targets"]}:
        raise ValueError("Unexpected notice set")
    result = []
    for case_id, line, topic, qualifier in spec["targets"]:
        case = cases[case_id]
        actual = inspect_conditions(case["body"].encode(), source_url=case["official_url"])
        lines = case["body"].splitlines()
        original_lines = exact_spans = all_spans = 0
        target = None
        for obs in actual["observations"]:
            original = lines[obs["line"] - 1]
            original_lines += original == obs["quote"]
            for field in [obs["topics"], obs["qualifiers"]]:
                for locations in field.values():
                    for m in locations:
                        all_spans += 1
                        exact_spans += original[m["start"] : m["end"]] == m["text"]
            if obs["line"] == line:
                target = obs
        hit = bool(
            target
            and topic in target["topics"]
            and (not qualifier or qualifier in target["qualifiers"])
        )
        result.append(
            {
                "id": case_id,
                "source_body_sha256": actual["source"]["sha256"],
                "source_lines": len(lines),
                "target_line": line,
                "matched_target": hit,
                "observations": len(actual["observations"]),
                "exact_lines": original_lines,
                "cue_spans": all_spans,
                "exact_spans": exact_spans,
                "omitted": actual["omitted"],
            }
        )
    sums = {
        k: sum(case[k] for case in result)
        for k in [
            "matched_target",
            "source_lines",
            "observations",
            "exact_lines",
            "cue_spans",
            "exact_spans",
        ]
    }
    return {
        "scope": "supplementary_source_inspection_public_development",
        "input_sha256": sha(raw),
        "targets_sha256": sha(spec_bytes),
        "cases": result,
        "notice_count": len(result),
        "totals": sums,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_path", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.input_path), indent=2, ensure_ascii=False))
