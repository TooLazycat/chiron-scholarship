"""Exercise the pinned RC4 public HTTP gateway on the synthetic scholarship fixture."""

import argparse
import asyncio
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

PRODUCT = "1069369ab65fe3def0ab51fe616a759306e65278"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product-checkout", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    root = args.product_checkout.resolve()
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
    changes = subprocess.check_output(["git", "status", "--porcelain", "-uall"], cwd=root)
    if head != PRODUCT or changes:
        parser.error("Use a clean detached checkout of the RC4 product commit.")

    # Load the fixture and both sides of the transport from the pinned checkout.
    sys.path[:0] = [str(root / "src"), str(root / "scripts")]
    from verify_remote_mcp import run

    from chiron.scholarship_demo import SOURCE, seed_scholarship_demo
    from chiron.service import Chiron

    with tempfile.TemporaryDirectory(prefix="chiron-builder-rehearsal-") as directory:
        folder = Path(directory)
        identities = seed_scholarship_demo(Chiron(folder))
        try:
            transport = asyncio.run(run(folder))
        except Exception as exc:
            transport = {"status": "FAILED", "scope": "tcp_loopback", "reason": type(exc).__name__}
        private_db = (folder / "private.sqlite3").exists()
    if transport["status"] == "PASSED" and (
        private_db
        or transport["stored_unique_opportunities"] != len(identities)
        or transport["unicode_matches_in_first_page"] < 1
    ):
        transport["status"] = "FAILED"
        transport["reason"] = "FIXTURE_OR_PUBLIC_ISOLATION_MISMATCH"
    report = {
        "schema": "chiron.builder-rehearsal/1",
        "product_commit": head,
        "observed_at": datetime.now(UTC).isoformat(),
        "fixture_source": SOURCE.id,
        "synthetic_records": len(identities),
        "private_db_created": private_db,
        "http": transport,
        "builder_connection": "NOT_TESTED",
        "model_turns": 0,
    }
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(output)
    else:
        print(output, end="")
    return {"PASSED": 0, "FAILED": 1, "BLOCKED": 2}[transport["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
