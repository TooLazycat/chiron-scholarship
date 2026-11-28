"""Measure a frozen candidate using the pinned 0.2.1 compatibility runner and original test suite."""

import argparse
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE = "1540673b00f0582e6dbb913e3a0755a72d8d836e"


def run(command, tree):
    env = {k: v for k, v in os.environ.items() if not k.startswith("CHIRON_") and k != "PYTHONPATH"}
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1")
    task = subprocess.run(command, cwd=tree, env=env, capture_output=True, timeout=450)
    if task.returncode not in (0, 1):
        raise RuntimeError(f"{Path(command[1]).name} exited {task.returncode}")
    return task.returncode


def old_data_differences(reference, candidate):
    differences = []
    expected = 0
    for name in ("fieldwork", "evaluation"):
        for f in (reference / "benchmarks" / name).rglob("*"):
            if f.is_file() and f.suffix in {".json", ".html"}:
                rel = f.relative_to(reference)
                expected += 1
                destination = candidate / rel
                if not destination.is_file() or f.read_bytes() != destination.read_bytes():
                    differences.append(rel.as_posix())
    return {"historical_json_html_files": expected, "changed_or_missing": sorted(differences)}


def evaluate(reference, candidate, environments):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=reference, text=True).strip()
    if commit != BASELINE:
        raise ValueError("Reference is not the immutable 0.2.1 release commit")
    harness = reference / "benchmarks/compatibility/gate.py"
    spec = importlib.util.spec_from_file_location("pinned_probe", harness)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    before = runner.source_fingerprints(candidate)
    with tempfile.TemporaryDirectory(prefix="chiron-candidate-gates-") as folder:
        tmp = Path(folder)

        def evaluate_abi(pair):
            core, sdk = pair
            abi = subprocess.check_output(
                [
                    core,
                    "-I",
                    "-c",
                    'import sys;print(f"{sys.version_info.major}{sys.version_info.minor}")',
                ],
                text=True,
            ).strip()
            gate_path, prior = tmp / f"gate-{abi}.json", tmp / f"prior-{abi}.json"
            main_exit = run(
                [
                    core,
                    harness,
                    "--tree",
                    candidate,
                    "--sdk-python",
                    sdk,
                    "--tests",
                    "--strict-local",
                    "--output",
                    gate_path,
                ],
                candidate,
            )
            if not gate_path.is_file():
                raise RuntimeError("Compatibility runner produced no result")
            result = json.loads(gate_path.read_bytes())
            sdk_run = result["unit_tests"]["sdk"]
            manifest = json.loads(
                (candidate / "configs/wheelhouses" / f"macos-arm64-cp{abi}.json").read_bytes()
            )
            expected = {row["name"]: row["version"] for row in manifest["wheels"]}
            actual = json.loads(
                subprocess.check_output(
                    [
                        sdk,
                        "-I",
                        "-c",
                        "import sys,json,importlib.metadata as m; print(json.dumps({n:m.version(n) for n in sys.argv[1:]}))",
                        *expected,
                    ]
                )
            )
            old_exit = run(
                [
                    core,
                    HERE / "legacy_suite.py",
                    "--baseline-tree",
                    reference,
                    "--tree",
                    candidate,
                    "--python",
                    sdk,
                    "--output",
                    prior,
                ],
                candidate,
            )
            old = json.loads(prior.read_bytes())
            old_units = old["run"]
            valid = (
                main_exit == old_exit == 0
                and len(actual) == 30
                and actual == expected
                and actual.get("certifi") == "2026.11.20"
                and result["measured_sources"]["before"]
                == result["measured_sources"]["after"]
                == before
                and result["platforms"]["core"]["python"] == result["platforms"]["sdk"]["python"]
                and sdk_run["successful"]
                and sdk_run["ran"] >= 248
                and old_units["ran"] == 248
                and old_units["passed"] == 246
                and len(old_units["skips"]) == 2
                and not old_units["failed"]
            )
            return abi, {
                "passed": valid,
                "candidate_version": result["source_version"],
                "platforms": result["platforms"],
                "actual_installed_sdk_distributions": actual,
                "sdk_lock_sha256": manifest["lock_sha256"],
                "candidate_tests": result["unit_tests"],
                "unmodified_021_tests_on_candidate_sdk": old_units,
                "local_gates": result["local_gates"],
                "mcp_public_calls": result["mcp_sdk_stdio"]["successful_calls"],
            }

        with ThreadPoolExecutor(max_workers=3) as pool:
            profiles = dict(pool.map(evaluate_abi, environments))
        if set(profiles) != {"312", "314", "315"}:
            raise ValueError("Three distinct release ABIs are required")
        records = tmp / "fields.json"
        fields_exit = run(
            [
                sys.executable,
                HERE / "public_contract.py",
                "--tree",
                reference,
                "--compare-tree",
                candidate,
                "--output",
                records,
            ],
            candidate,
        )
        fields = json.loads(records.read_bytes())
    after = runner.source_fingerprints(candidate)
    fixtures = old_data_differences(reference, candidate)
    revision = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=candidate, capture_output=True, text=True
    )
    pristine = revision.returncode == 0 and not subprocess.check_output(
        ["git", "status", "--porcelain"], cwd=candidate
    )
    return {
        "schema_version": 1,
        "checked_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "historical_commit": BASELINE,
        "candidate_clean_git_commit": revision.stdout.strip() if pristine else None,
        "candidate_versions": sorted({item["candidate_version"] for item in profiles.values()}),
        "source_fingerprints_before": before,
        "source_fingerprints_after": after,
        "historical_fixtures": fixtures,
        "macos_arm64_by_abi": dict(sorted(profiles.items())),
        "public_sample_old_and_new": fields,
        "passed": before == after
        and all(row["passed"] for row in profiles.values())
        and not fixtures["changed_or_missing"]
        and fields_exit == 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-tree", required=True, type=Path)
    parser.add_argument("--tree", required=True, type=Path)
    parser.add_argument(
        "--environment",
        action="append",
        nargs=2,
        metavar=("CORE_PYTHON", "SDK_PYTHON"),
        required=True,
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    envs = [tuple(Path(p).absolute() for p in pair) for pair in args.environment]
    if len(envs) != 3:
        parser.error("Supply each of the three ABI environments once")
    report = evaluate(args.baseline_tree.resolve(), args.tree.resolve(), envs)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
