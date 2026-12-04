"""Compare isolated product commits on the same team-authored development capture only."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TEAM = "5ca95c1548d5e4cb5c5f9648c507515739da7884"
PUBLIC = "e2150661f7e24d6f969bff772c66c4f1bf302d91"
ORIGINAL = "d4572c2176082aa926645593751c7d3da62050c8"
BENCH = Path("benchmarks/scholarship")
STUDY = BENCH / "real-notices"
INPUT = "development.real.inputs.json"
GOLD = "development.real.gold.json"
ALLOW = [
    "src/chiron",
    *(str(BENCH / p) for p in ("evaluate.py", "metrics.py", "gold.schema.json")),
    *(
        str(STUDY / p)
        for p in (INPUT, GOLD, "team_metrics.py", "extraction-prompt.ko.md", "run_b_eval.py")
    ),
]


def cmd(args, *, cwd=None):
    return subprocess.check_output(
        [str(x) for x in args],
        cwd=cwd,
        text=True,
        env=os.environ | {"PYTHONPATH": "", "PYTHONNOUSERSITE": "1"},
    )


def checkout(parent, revision):
    sha = cmd(["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=ROOT).strip()
    dest = parent / sha
    if not dest.exists():
        cmd(["git", "clone", "--quiet", "--shared", "--no-checkout", ROOT, dest])
        cmd(["git", "sparse-checkout", "set", "--no-cone", *["/" + p for p in ALLOW]], cwd=dest)
        cmd(["git", "checkout", "-q", "--detach", sha], cwd=dest)
    if cmd(["git", "rev-parse", "HEAD"], cwd=dest).strip() != sha or cmd(
        ["git", "status", "--porcelain"], cwd=dest
    ):
        raise ValueError("Expected a clean frozen engine checkout")
    return dest


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(out, candidate=None, native=False):
    out.mkdir(parents=True, exist_ok=True)
    code = out / "engines"
    code.mkdir(exist_ok=True)
    referee = checkout(code, TEAM)
    tool = referee / BENCH / "evaluate.py"
    driver = ROOT / BENCH / "evaluate.py" if native else tool
    data, gold = referee / STUDY / INPUT, referee / STUDY / GOLD
    validation = json.loads(
        cmd([sys.executable, tool, "validate", "--input", data, "--gold", gold])
    )
    inp = json.loads(data.read_bytes())
    truth = json.loads(gold.read_bytes())
    if (
        truth["partition"] != "development"
        or len(inp["cases"]) != 10
        or len(inp["synthetic_profiles"]) != 7
    ):
        raise ValueError("Only the fixed 10-notice, 7-profile development set may be evaluated")
    commits = {"v033": PUBLIC, "original_main": ORIGINAL, "team": TEAM}
    if candidate:
        commits["candidate"] = candidate
    result = {
        "referee_commit": TEAM,
        "predictor_task_identity": "native_record_key" if native else "historical_case_key",
        "predictor_driver_sha256": sha(driver),
        "validation": validation,
        "hashes": {
            p.name: sha(p)
            for p in (
                data,
                gold,
                tool,
                referee / BENCH / "metrics.py",
                referee / BENCH / "gold.schema.json",
                referee / STUDY / "team_metrics.py",
                referee / STUDY / "extraction-prompt.ko.md",
                referee / STUDY / "run_b_eval.py",
            )
        },
        "arms": {},
    }
    for name, ref in commits.items():
        root = checkout(code, ref)
        pred = out / (name + "-predictions.json")
        score = out / (name + "-score.json")
        cmd(
            [
                sys.executable,
                driver,
                "predict",
                "--input",
                data,
                "--engine-root",
                root,
                "--experiment-id",
                "team21-development-frozen",
                "--method",
                "rules",
                "--emit-tasks",
                *(["--product-notice-identity"] if native else []),
                "--output",
                pred,
            ]
        )
        cmd(
            [
                sys.executable,
                tool,
                "score",
                "--predictions",
                pred,
                "--gold",
                gold,
                "--input",
                data,
                "--output",
                score,
            ]
        )
        summary = json.loads(cmd([sys.executable, referee / STUDY / "team_metrics.py", score]))
        raw = json.loads(pred.read_bytes())
        tasks = {
            key: r["extraction_task"]
            for key, r in raw["records"].items()
            if r["extraction_task"]["supplement_requested"]
            and r["extraction_task"]["next_action"] == "ANALYZE_BOUND_EXCERPTS"
        }
        (out / (name + "-tasks.json")).write_text(
            json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        result["arms"][name] = {
            "commit": raw["engine_revision"],
            "source_sha256": raw["engine_source_sha256"],
            "metrics": summary,
            "supplement_tasks": len(tasks),
            "task_ids": list(tasks),
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--workdir",
        type=Path,
        required=True,
        help="Scratch path outside the repository, for inputs and predictions",
    )
    p.add_argument("--candidate", help="Optional committed candidate engine")
    p.add_argument(
        "--native-task-evaluator",
        action="store_true",
        help="Use native record IDs for task hashes; scores still use the fixed team referee",
    )
    opt = p.parse_args()
    if opt.workdir.resolve().is_relative_to(ROOT):
        p.error("Choose scratch storage outside this checkout")
    run(opt.workdir.resolve(), opt.candidate, opt.native_task_evaluator)
