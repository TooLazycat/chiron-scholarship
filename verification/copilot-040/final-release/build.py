"""Rebuild the local Public Alpha kit and exercise upgrades from both published 0.3.3 and RC1."""

import argparse
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "rc1-packaging"))
from build_candidate import build  # noqa: E402

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--commit", required=True)
    for name in ("baseline", "rc1", "extra-wheels", "release-root"):
        p.add_argument("--" + name, type=Path, required=True)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="chiron-public-alpha-") as work:
        print(
            build(
                Path(work),
                args.commit,
                args.baseline.resolve(),
                args.rc1.resolve(),
                args.extra_wheels.resolve(),
                args.release_root.resolve(),
                version="0.4.0",
                from_rc1=True,
            )
        )
