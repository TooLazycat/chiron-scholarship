"""고정된 합성 시나리오에서 실제 준비 상태 API에 연구 정책만 바꾸어 전달한다."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from functools import partial
from pathlib import Path
from unittest.mock import patch


def compare(product):
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=product, text=True).strip()

    if git("status", "--porcelain", "--", "src", "benchmarks/qualification_readiness"):
        raise ValueError("제품 소스와 합성 시험 입력을 먼저 고정하세요.")
    sys.path[:0] = [str(product / "src"), str(product / "benchmarks/qualification_readiness")]
    import evaluate

    from chiron.readiness import assess_readiness

    rows = []
    for confirmation in (False, True):
        for policy in ("off", "publisher_proof"):
            # 기존 합성 실행기의 입력과 기대값을 유지하고 실제 API의 키워드만 지정한다.
            with patch(
                "chiron.readiness.assess_readiness",
                partial(assess_readiness, rejection_policy=policy),
            ):
                run = evaluate.evaluate(False, confirmation)
            pairs = Counter((r["expected"], r["observed"]) for r in run["cases"])
            rows.append(
                {
                    "cohort": "synthetic_confirmation" if confirmation else "synthetic_development",
                    "input_sha256": run["cases_sha256"],
                    "policy": policy,
                    "summary": run["summary"],
                    "confusion": [
                        {"expected": g, "observed": p, "count": n}
                        for (g, p), n in sorted(pairs.items())
                    ],
                }
            )
    return {"product_commit": git("rev-parse", "HEAD"), "model_calls": 0, "runs": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.product.resolve()), indent=2, ensure_ascii=False))
