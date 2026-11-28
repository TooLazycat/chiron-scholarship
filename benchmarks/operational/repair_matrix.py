"""Run the same fixed synthetic repair checks against a selected CHIRON source tree."""

import argparse
import hashlib
import importlib
import json
import platform
import sys
import unittest
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TEST_PATH = ROOT / "tests/test_collector_repair_022.py"


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(engine):
    sys.path[:0] = [str(engine / "src"), str(ROOT)]
    # The test package also adds its local checkout to sys.path. Load the requested
    # package namespace first, and verify every measured implementation's actual file.
    importlib.import_module("chiron")
    suites = importlib.import_module("tests.test_collector_repair_022")
    cases = unittest.defaultTestLoader.loadTestsFromTestCase(suites.CollectorRepairTests)
    items = []
    for case in cases:
        result = unittest.TestResult()
        case.run(result)
        outcome = "pass" if result.wasSuccessful() else "error" if result.errors else "fail"
        details = result.errors or result.failures
        observed = None
        if details:
            traceback_lines = details[0][1].strip().splitlines()
            observed = next(
                (line for line in traceback_lines if line.startswith("AssertionError")),
                traceback_lines[-1],
            )
        items.append(
            {
                "case": case.id().rsplit(".", 1)[-1],
                "outcome": outcome,
                "observed": observed,
            }
        )
    files = (
        "collection_repair.py",
        "collection_jobs.py",
        "collectors/runtime.py",
        "collectors/discovery.py",
        "collectors/factory.py",
    )
    fingerprints = {}
    for path in files:
        module = importlib.import_module("chiron." + path.removesuffix(".py").replace("/", "."))
        actual = Path(module.__file__).resolve()
        if actual != engine / "src/chiron" / path:
            raise RuntimeError("Test imported CHIRON from a different checkout")
        fingerprints[path] = sha(actual)
    return {
        "measured_at": datetime.now(UTC).isoformat(),
        "mode": "synthetic_isolated_worker_and_factory",
        "python": platform.python_version(),
        "checks_sha256": sha(TEST_PATH),
        "implementation_sha256": fingerprints,
        "total": len(items),
        "passed": sum(row["outcome"] == "pass" for row in items),
        "cases": items,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output file already exists")
    measured = run(args.engine.resolve())
    args.output.write_text(
        json.dumps(measured, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"{measured['passed']}/{measured['total']} synthetic checks matched expectations.")
