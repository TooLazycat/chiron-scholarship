"""Read-only synthetic shortlist comparisons. Supply the product src via PYTHONPATH."""

import argparse
import hashlib
import json
import platform
import sys
import tempfile
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from time import perf_counter

import chiron.service as implementation
from chiron.scholarship_demo import CLOCK
from chiron.service import Chiron
from tests.support import notice, scan
from tests.test_extraction import detail
from tests.test_financial_portfolios import grade, seed

PANEL = Path(__file__).with_name("panel.json")
TITLES = {
    "scholarship": ("등록금 장학금", "scholarship"),
    "grant": ("생활비 지원", "financial_support"),
    "work": ("교내 근로", "student_work"),
    "internship": ("현장 인턴", "internship"),
}


def authored(key, kind, lines):
    suffix, category = TITLES[kind]
    item = replace(notice(key, title=f"합성 {key} {suffix}"), categories=(category,))
    body = [
        f"신청기간: {CLOCK.date() - timedelta(days=1)} ~ {CLOCK.date() + timedelta(days=4)}",
        "지원 자격: 재학생",
        "중복 신청: 가능",
        "중복 수혜: 가능",
        "결과 발표일: 2026-12-20",
        *lines,
    ]
    return replace(detail(*body, item=item).record, requirements_complete=True)


def memory_bytes():
    try:
        import resource
    except ImportError:
        return None
    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return value if sys.platform == "darwin" else value * 1024


def evaluate(revision):
    panels = json.loads(PANEL.read_text())
    public_input = PANEL.with_name("public-excerpts.json")
    public = json.loads(public_input.read_text())
    panels["public_excerpt_replay"] = [
        [
            case["case"],
            "work",
            case["lines"],
            "scholarship",
            ["면접 일시: 2025-07-01 10:00 ~ 11:00"],
            "needs_verification",
        ]
        for case in public
    ]
    results = {}
    checks = {}
    total_time = 0
    for stage, cases in panels.items():
        rows = []
        for key, kind1, lines1, kind2, lines2, expected in cases:
            with tempfile.TemporaryDirectory(prefix="chiron-finance-") as tmp:
                service = Chiron(Path(tmp))
                owner = service.memory.create_account()["token"]
                service.memory.put_financial_context(
                    owner,
                    {"prior_awards": []},
                    confirmed=True,
                    expected_version=0,
                    profile_patch={"enrollment": "enrolled"},
                )
                a, b = authored("a", kind1, lines1), authored("b", kind2, lines2)
                service.public.apply([scan(a, b, observed=CLOCK.isoformat())])
                start = perf_counter()
                try:
                    response = service.scholarships(owner, clock=CLOCK, compare_ids=[a.key, b.key])
                    row = response["portfolios"]["combinations"][0]
                    actual = row.get("attendance", {}).get("status", "no_schedule_result")
                    app, award = (
                        row["simultaneous_applications"],
                        row["simultaneous_awards_if_selected"],
                    )
                except ValueError as exc:
                    actual = "unsupported_shortlist"
                    app, award = None, None
                    if not any(
                        msg in str(exc) for msg in ("stored financial", "classified scholarships")
                    ):
                        raise
                total_time += perf_counter() - start
                rows.append(
                    {
                        "case": key,
                        "expected": expected,
                        "observed": actual,
                        "application": app,
                        "award": award,
                    }
                )
        results[stage] = rows
        checks[stage] = {
            "correct": sum(r["expected"] == r["observed"] for r in rows),
            "total": len(rows),
        }
    with tempfile.TemporaryDirectory(prefix="chiron-finance-") as tmp:
        service = Chiron(Path(tmp))
        owner = service.memory.create_account()["token"]
        service.memory.put_financial_context(
            owner,
            {"prior_awards": []},
            confirmed=True,
            expected_version=0,
            profile_patch={"enrollment": "enrolled"},
        )
        keys = seed(service.public)
        result = service.scholarships(owner, clock=CLOCK, compare_ids=list(keys.values()))
        expected, actual = grade(result["portfolios"]["combinations"], keys)
        checks["legacy_application_award_amount"] = {
            "correct": sum(v == actual.get(k) for k, v in expected.items()),
            "total": len(expected),
        }
    root = Path(implementation.__file__).parent
    modules = (
        "financial_portfolios.py",
        "portfolio_schedule.py",
        "scholarship.py",
        "service.py",
        "collectors/extraction.py",
        "financial_opportunities.py",
        "opportunities.py",
        "matching.py",
    )
    return {
        "product": revision,
        "algorithm_file_sha256": {
            path: hashlib.sha256((root / path).read_bytes()).hexdigest()
            for path in modules
            if (root / path).exists()
        },
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "clock": CLOCK.isoformat(),
        "public_excerpt_sha256": hashlib.sha256(public_input.read_bytes()).hexdigest(),
        "model_calls": 0,
        "panel_sha256": hashlib.sha256(PANEL.read_bytes()).hexdigest(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "rows": results,
        "checks": checks,
        "shortlist_service_sum_ms": round(total_time * 1000, 3),
        "process_peak_rss_bytes": memory_bytes(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--product", default="v0.3.3 working tree based on 951d887")
    print(json.dumps(evaluate(parser.parse_args().product), ensure_ascii=False, indent=2))
