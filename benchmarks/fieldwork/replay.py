"""Verify and replay archived public observations into an operator-selected database."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from benchmarks.fieldwork.verify import audit  # noqa: E402
from chiron.sample import replay_observations  # noqa: E402


def replay(data_dir: Path, *, include_legacy: bool = False) -> dict:
    audit()
    return replay_observations(data_dir, include_legacy=include_legacy)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument(
        "--include-legacy", action="store_true", help="Also replay the 106 public baseline notices"
    )
    args = parser.parse_args()
    print(
        json.dumps(
            replay(args.data_dir, include_legacy=args.include_legacy), ensure_ascii=False, indent=2
        )
    )
