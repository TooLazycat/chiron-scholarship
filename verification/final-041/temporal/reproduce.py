"""고정한 제품의 접수 상태와 일정용 마감일을 네 합성 공고에서 재생한다."""

import argparse
import io
import json
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

CASES = (
    (
        "reversed_days",
        "접수 시작일: 2031.4.18\n접수 마감일: 2031.4.14",
        "2031-04-16T12:00:00+09:00",
        "unknown",
        None,
    ),
    (
        "reversed_hours",
        "접수 시작일: 2031.4.18 14:00\n접수 마감일: 2031.4.18 11:00",
        "2031-04-18T12:00:00+09:00",
        "unknown",
        None,
    ),
    (
        "corrected_window",
        "접수 기간: 2031.4.12 ~ 2031.4.24",
        "2031-04-16T12:00:00+09:00",
        "upcoming",
        "2031-04-24",
    ),
    (
        "separate_cancellation",
        "접수 기간: 2031.4.18 ~ 2031.4.14\n모집 상태: 취소",
        "2031-04-16T12:00:00+09:00",
        "closed",
        None,
    ),
)


def observe():
    from chiron.matching import deadline_state
    from chiron.scheduler import schedule
    from chiron.scholarship import application_window
    from tests.test_eligibility_revisions import capture

    rows = []
    for key, body, when, expected_state, expected_deadline in CASES:
        clock = datetime.fromisoformat(when)
        item = capture(body).storage()
        status = deadline_state(item, clock)
        deadline = (schedule(item, None, clock=clock)["official_deadline"] or {}).get("value")
        rows.append(
            {
                "id": key,
                "text": body,
                "as_of": when,
                "expected_availability": expected_state,
                "expected_deadline": expected_deadline,
                "actual_availability": status,
                "application_window": application_window(item, clock),
                "schedule_official_deadline": deadline,
                "passed": (expected_state, expected_deadline) == (status, deadline),
            }
        )
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--product", required=True)
    args = parser.parse_args()
    git = ["git", "-C", str(Path(__file__).resolve().parents[3])]
    sha = subprocess.check_output(
        [*git, "rev-parse", "--verify", args.product + "^{commit}"], text=True
    ).strip()
    paths = [
        "src/chiron",
        "tests/__init__.py",
        "tests/support.py",
        "tests/test_eligibility_revisions.py",
    ]
    archived = subprocess.check_output([*git, "archive", "--format=zip", sha, *paths])
    with tempfile.TemporaryDirectory() as folder:
        with ZipFile(io.BytesIO(archived)) as archive:
            archive.extractall(folder)
        sys.path[:0] = [str(Path(folder) / "src"), folder]
        print(json.dumps(observe(), ensure_ascii=False, indent=2))
