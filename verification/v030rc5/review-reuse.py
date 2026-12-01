"""Reopen one RC4 operator-reviewed public fixture with the RC5 source in this repository."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

RC4 = "bd45ad9403846f6a640ea1cee78071a5a2adb687"
ROOT = Path(__file__).resolve().parents[2]
# Each probe imports CHIRON in a fresh interpreter from a single named checkout.
BOOT = """
import json, sys
from pathlib import Path
checkout, data, *args = sys.argv[1:]
sys.path[:0] = [str(Path(checkout) / "src"), checkout]
from chiron import __version__
from chiron.hybrid_extraction import extraction_task
from chiron.service import Chiron
"""
WRITE = """
from tests.test_hybrid_extraction import HybridExtractionTest
case = HybridExtractionTest()
case.setUp()
try:
    case.chiron = Chiron(Path(data))
    source = case.capture(case.clause)
    task = extraction_task(source)
    receipt = case.chiron.public.apply_eligibility_proposal(case.key, case.proposal(task))
    print(json.dumps(dict(version=__version__, id=case.key, task_sha256=task["task_sha256"],
                          stored=receipt["status"])))
finally:
    case.doCleanups()
"""
READ = """
source = Chiron(Path(data), public_read_only=True).public.get(args[0])
review = source["notice_analysis"]["supplement_review"]
print(json.dumps(dict(version=__version__, id=source["id"], task_sha256=extraction_task(source)["task_sha256"],
                      stored_sha256=review["task_sha256"], complete=source["requirements_complete"])))
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rc4", required=True, type=Path, help=f"Clean checkout at {RC4}")
    old = parser.parse_args().rc4.resolve()
    if subprocess.check_output(
        ["git", "-C", old, "rev-parse", "HEAD"], text=True
    ).strip() != RC4 or subprocess.check_output(
        ["git", "-C", old, "status", "--porcelain", "--", "src", "tests/test_hybrid_extraction.py"]
    ):
        parser.error("Use the specified RC4 commit with unchanged source and fixture.")
    with tempfile.TemporaryDirectory(prefix="chiron-reviewed-fixture-") as data:
        command = [sys.executable, "-I", "-B", "-c"]
        writer = json.loads(subprocess.check_output([*command, BOOT + WRITE, old, data]))
        reader = json.loads(
            subprocess.check_output([*command, BOOT + READ, ROOT, data, writer["id"]])
        )
    matched = (
        writer["version"] == "0.3.0rc4"
        and reader["version"] == "0.3.0rc5"
        and writer["stored"] == "stored"
        and writer["id"] == reader["id"]
        and reader["task_sha256"] == writer["task_sha256"] == reader["stored_sha256"]
        and reader["complete"] is False
    )
    report = {
        "scope": "One synthetic operator-reviewed public SQLite rule; offline",
        "reproduce": "python verification/v030rc5/review-reuse.py --rc4 ../chiron-rc4-gate",
        "writer_commit": RC4,
        "writer": writer,
        "reader": reader,
        "reader_source_sha256": {
            name: hashlib.sha256((ROOT / "src/chiron" / name).read_bytes()).hexdigest()
            for name in ("hybrid_extraction.py", "opportunities.py", "completeness.py")
        },
        "passed": matched,
    }
    print(json.dumps(report, indent=2))
    return 0 if matched else 1


if __name__ == "__main__":
    sys.exit(main())
