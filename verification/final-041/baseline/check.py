"""고정 개발 공고 회귀와 동일 요청의 모델 녹화 재생을 한 제품 커밋에서 확인한다."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "verification/readiness-041/hybrid"
DEV = ROOT / "verification/persistent-eligibility"


def read(path):
    return json.loads(path.read_bytes())


def run(program, *args):
    subprocess.run([sys.executable, program, *args], cwd=ROOT, check=True)


def check(revision, work):
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", revision + "^{commit}"], cwd=ROOT, text=True
    ).strip()
    cache = work / "engines"
    common = ["--candidate", commit, "--workdir", cache]
    run(DEV / "measure_development.py", *common, "--output", work / "rules.json")
    run(DEV / "observe_readiness.py", *common, "--output", work / "readiness.json")
    run(
        ROOT / "verification/readiness-041/development/score_deadlines.py",
        *common,
        "--output",
        work / "deadlines.json",
    )
    rules, readiness, deadlines = (
        read(work / name) for name in ("rules.json", "readiness.json", "deadlines.json")
    )
    model_args = ["--engine", cache / commit, "--cache", cache]
    run(
        STUDY / "evaluate.py",
        "prepare",
        *model_args,
        "--registration",
        work / "issued.json",
        "--batch",
        work / "batch",
    )
    current = read(work / "issued.json")
    registration = read(STUDY / "registration.json")
    summary = {
        "product": commit,
        "frozen_input_sha256": readiness["input_sha256"],
        "as_of": readiness["as_of"],
        "rules": {
            k: rules[k]
            for k in (
                "case_records_sha256",
                "product_source_sha256",
                "predictor_settings_sha256",
                "accuracy",
                "abstained",
                "strict_typed_leaf_recall",
                "false_eligible_among_noneligible",
                "false_ineligible_among_nonineligible",
                "ineligible_recall",
                "eligible_recall",
                "strict_leaf_recall_including_unparsed",
                "rule_returned",
            )
        },
        "availability": dict(
            sorted(Counter(r["availability"] for r in readiness["notices"].values()).items())
        ),
        "deadline_day": deadlines["verified_day_matches"],
        "deadline_instant": deadlines["verified_instant_matches"],
        "hybrid": {
            "issued_notices": len(current["issued_task_sha256"]),
            "segments": current["segments"],
            "request_sha256": current["request_sha256"],
            "registered_batch_matches": current == registration,
            "new_model_calls": 0,
        },
    }
    hybrid = summary["hybrid"]
    if current != registration:
        hybrid.update(outcome="different_request_no_replay", corroborated=None)
        return summary
    raw = STUDY / "response.json"
    if (
        hashlib.sha256(raw.read_bytes()).hexdigest()
        != read(STUDY / "result.json")["raw_response_sha256"]
    ):
        raise ValueError("과거 실제 응답의 지문이 다릅니다.")
    run(
        STUDY / "evaluate.py",
        "score",
        *model_args,
        "--registration",
        STUDY / "registration.json",
        "--response",
        raw,
        "--output",
        work / "hybrid.json",
    )
    scored = read(work / "hybrid.json")
    hybrid.update(
        outcome=scored["outcome"],
        raw_response_sha256=scored["raw_response_sha256"],
        schema_valid=scored["schema_valid"],
        runtime_valid=scored["runtime_valid"],
        corroborated=scored["corroborated"],
        rules_vs_hybrid=scored["rules_vs_hybrid"],
        reasons=dict(
            sorted(
                Counter(
                    claim.get("reason", claim["status"])
                    for review in scored["reviews"].values()
                    for claim in review["claims"]
                ).items()
            )
        ),
    )
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="chiron-041-baseline-") as folder:
        summary = check(args.revision, Path(folder))
    args.output.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
