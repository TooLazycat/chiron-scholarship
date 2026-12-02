"""Compare recorded proposals on identical synthetic inputs against the exact public tag."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "benchmarks/scholarship/rc6_study.py"
PANEL = ROOT / "verification/v030rc6/experiment"
ALPHA = "13a8d814a75d58b34c5c038f580eb86c543a6747"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evaluate(engine, directory):
    capture = directory / "captured.json"
    result = directory / "scored.json"
    panel = PANEL
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(STUDY),
            "capture",
            "--engine",
            str(engine),
            "--input",
            str(panel / "development.inputs.json"),
            "--proposals",
            str(panel / "proposals.json"),
            "--output",
            str(capture),
        ],
        check=True,
        capture_output=True,
        timeout=90,
    )
    files = {
        "input": "development.inputs.json",
        "gold": "development.gold.json",
        "structure": "structure.gold.json",
        "freeze": "freeze.json",
        "model": "neutral.response.json",
        "model-receipt": "neutral.batch.json",
        "adjudication": "claim-adjudication.json",
        "proposals": "proposals.json",
    }
    args = [arg for key, name in files.items() for arg in ("--" + key, str(panel / name))]
    subprocess.run(
        [
            sys.executable,
            "-I",
            str(STUDY),
            "compare",
            *args,
            "--baseline",
            str(capture),
            "--candidate",
            str(capture),
            "--output",
            str(result),
        ],
        check=True,
        capture_output=True,
        timeout=90,
    )
    captured, score = (json.loads(p.read_bytes()) for p in (capture, result))
    return {
        "engine_commit": captured["engine_commit"],
        "engine_source_sha256": captured["engine_source_sha256"],
        "proposals_sha256": captured["proposals_sha256"],
        "input_sha256": captured["input_sha256"],
        "rules": score["arms"]["rc6_rules"],
        "hybrid": score["arms"]["rc6_hybrid"],
        "model_only_replayed": score["arms"]["work_model_only"],
        "changed_by_review": score["review_changed"],
        "worsened_by_review": score["worsened_by_review"],
        "model_calls_during_replay": 0,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--alpha", required=True, type=Path)
    cli.add_argument("--output", required=True, type=Path)
    args = cli.parse_args()
    if (
        subprocess.check_output(["git", "-C", args.alpha, "rev-parse", "HEAD"], text=True).strip()
        != ALPHA
    ):
        cli.error("The baseline checkout must be the published v0.3.1 product")
    if subprocess.check_output(
        ["git", "-C", args.alpha, "status", "--porcelain", "--", "src/chiron"]
    ):
        cli.error("The baseline source must be clean")
    measured = {}
    for name, tree in (("public_alpha", args.alpha), ("candidate", ROOT)):
        with tempfile.TemporaryDirectory(prefix="chiron-hybrid-oss-") as tmp:
            measured[name] = evaluate(tree, Path(tmp))
    report = {
        "panel": "public synthetic development, 13 notices x 4 synthetic profiles",
        "mode": "recorded model output replay",
        "scorer_sha256": sha(STUDY),
        **measured,
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
