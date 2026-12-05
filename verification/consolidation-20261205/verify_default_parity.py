"""두 깨끗한 체크아웃에서 기본 공고 수집과 자격 응답 전체를 비교한다."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime
from inspect import signature
from pathlib import Path


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def measure(engine, candidate, development):
    sys.path[:0] = [str(engine / "src"), str(candidate / "scripts")]
    from research_scoped_compare import (
        CONTRAST,
        CONTRAST_INPUT,
        FIXTURES,
        INPUT,
        capture,
        pinned,
    )

    from chiron.collectors.extraction import extract_detail
    from chiron.matching import eligibility
    from chiron.readiness import assess_readiness

    panels = {}
    for name, source, checksum in [
        ("development", development, FIXTURES[INPUT]),
        ("synthetic", CONTRAST / "contrast-inputs.json", CONTRAST_INPUT),
    ]:
        snapshot = capture(pinned(source, checksum), False)
        matching, readiness = {}, {}
        for notice, row in snapshot.items():
            clock = datetime.fromisoformat(row["clock"])
            for applicant, profile in row["profiles"].items():
                key = notice + "@" + applicant
                matching[key] = digest(eligibility(row["opportunity"], profile))
                readiness[key] = digest(assess_readiness(row["opportunity"], profile, clock=clock))
        panels[name] = {
            "input_sha256": checksum,
            "notices": len(snapshot),
            "pairs": len(readiness),
            "snapshot_sha256": digest(snapshot),
            "matching_responses_sha256": digest(matching),
            "readiness_responses_sha256": digest(readiness),
        }
    defaults = {}
    for fn, key in [
        (eligibility, "rejection_policy"),
        (assess_readiness, "rejection_policy"),
        (extract_detail, "capture_necessity"),
    ]:
        param = signature(fn).parameters.get(key)
        defaults[fn.__name__ + "." + key] = param.default if param else None
    return {"panels": panels, "defaults": defaults}


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--development-input", type=Path, required=True)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    development = args.development_input.resolve()
    if args.worker:
        print(
            json.dumps(
                measure(args.worker.resolve(), candidate, development),
                ensure_ascii=False,
            )
        )
        return
    reports = {}
    for label, checkout in (
        ("baseline", args.baseline.resolve()),
        ("candidate", candidate),
    ):
        if git(checkout, "status", "--porcelain"):
            raise SystemExit("미커밋 파일이 있는 체크아웃입니다.")
        cmd = [sys.executable, __file__, *sys.argv[1:], "--worker", str(checkout)]
        env = {key: value for key, value in os.environ.items() if not key.startswith("CHIRON_")}
        env.update(PYTHONHASHSEED="11", PYTHONPATH="")
        reports[label] = json.loads(subprocess.check_output(cmd, env=env))
        reports[label]["commit"] = git(checkout, "rev-parse", "HEAD")
    same = reports["baseline"]["panels"] == reports["candidate"]["panels"]
    print(json.dumps({"equal": same, **reports}, ensure_ascii=False, indent=2))
    if not same:
        raise SystemExit("기본 수집 또는 판정 응답이 다릅니다.")


if __name__ == "__main__":
    main()
