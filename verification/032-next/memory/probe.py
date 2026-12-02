"""Evaluate the same synthetic account scenarios against the source selected by PYTHONPATH."""

import hashlib
import json
import platform
import sys
import unittest
from pathlib import Path

import chiron.applications
import chiron.career_memory

ROOT = Path(__file__).resolve().parents[3]
SUITE = "tests.test_draft_evidence_lifecycle"


def main():
    sys.path.append(str(ROOT))
    results = {}
    for group in unittest.defaultTestLoader.loadTestsFromName(SUITE):
        for case in group:
            run = unittest.TestResult()
            case.run(run)
            key = case.id().removeprefix(SUITE + ".")
            if run.errors or run.failures:
                _, detail = (run.errors or run.failures)[0]
                line = next(
                    (
                        line
                        for line in detail.splitlines()
                        if line.startswith(("KeyError:", "AssertionError:"))
                    ),
                    None,
                )
                if not line:
                    raise RuntimeError(detail)
                results[key] = {"passed": False, "observed": line}
            else:
                results[key] = {"passed": True}
    evidence = {
        "fixture": "Separate synthetic accounts, disposable databases, no network",
        "python": platform.python_version(),
        "sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in (
                Path(chiron.applications.__file__),
                Path(chiron.career_memory.__file__),
                ROOT / "tests/test_draft_evidence_lifecycle.py",
            )
        },
        "scenarios": len(results),
        "passed": sum(item["passed"] for item in results.values()),
        "observations": results,
    }
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
