"""Reproducible local command latency using a synthetic DB."""

import json
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from chiron.demo import DEMO_NOW, seed  # noqa: E402
from chiron.service import Chiron  # noqa: E402


def samples(operation, n=40):
    operation()
    times = []
    for _ in range(n):
        start = time.perf_counter()
        operation()
        times.append((time.perf_counter() - start) * 1000)
    return {
        "n": n,
        "p50_ms": round(statistics.median(times), 3),
        "p95_ms": round(statistics.quantiles(times, n=100, method="inclusive")[94], 3),
    }


def main():
    with TemporaryDirectory(prefix="chiron-bench-") as directory:
        chiron = Chiron(Path(directory))
        keys = seed(chiron)
        token = chiron.memory.create_account()["token"]
        chiron.memory.put_profile(token, {"major": "전력", "enrollment": "enrolled"})
        experience = chiron.memory.put_experience(
            token,
            {
                "title": "전력 실습",
                "action": "합성 데이터 10개를 분류했습니다.",
                "status": "user_confirmed",
            },
        )
        as_of = datetime.fromisoformat(DEMO_NOW)
        results = {
            "public_search_including_coverage": samples(chiron.public.search),
            "recommendation_including_coverage": samples(
                lambda: chiron.recommendations(token, clock=as_of)
            ),
            "idempotent_draft_with_evidence_check": samples(
                lambda: chiron.prepare(
                    token, keys["energy"], question_id="demo-1", experience_ids=[experience["id"]]
                )
            ),
        }
    print(
        json.dumps({"mode": "fixture", "external_api_calls": 0, "measurements": results}, indent=2)
    )


if __name__ == "__main__":
    main()
