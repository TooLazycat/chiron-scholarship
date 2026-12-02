"""Run curated synthetic panels through collection, private profile and portfolio services."""

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from chiron.scholarship_demo import CLOCK
from chiron.service import Chiron
from tests.support import notice, scan
from tests.test_extraction import detail


def run(panel):
    with TemporaryDirectory() as temp:
        service = Chiron(Path(temp))
        token = service.memory.create_account()["token"]
        service.memory.put_financial_context(
            token,
            {"prior_awards": []},
            confirmed=True,
            expected_version=0,
            profile_patch={"enrollment": "enrolled"},
        )
        keys = {}
        for key, value, day, time, purpose, rule in panel["offers"]:
            payment = "지급 예정일" if rule == "estimated_day" else "지급일"
            award = {
                "same_purpose": "가능 (단, 동일 목적 중복 수혜 불가)",
                "forbidden": "불가",
            }.get(rule, "가능")
            lines = [
                "신청기간: 2026-11-30 ~ 2026-12-04",
                "지원 자격: 재학생",
                f"중복 신청: {'불가' if rule == 'forbid_application' else '가능'}",
                f"중복 수혜: {award}",
                f"지원 용도: {'생활비' if purpose == 'living' else '등록금'}",
                f"지원 금액: 1회 {'최대 ' if rule == 'range_amount' else ''}{value}만원",
                f"{payment}: 2027-01-{day:02d}",
                "면접 일시: 추후 공지" if time == "pending" else f"면접 일시: 2026-12-20 {time}",
            ]
            if rule == "repayable":
                lines.append("반환 조건: 조기 종료하면 반환")
            record = detail(
                *lines,
                item=replace(notice(key, title=f"합성 {key} 장학금"), categories=("scholarship",)),
            ).record
            service.public.apply(
                [scan(replace(record, requirements_complete=True), observed=CLOCK.isoformat())]
            )
            keys[record.key] = key
        portfolios = service.scholarships(token, clock=CLOCK, compare_ids=list(keys))["portfolios"]
    return [
        [
            int(row["by_kst_date"][-2:]),
            row["conditional_amount_krw"] // 10000,
            sorted("".join(sorted(keys[key] for key in ids)) for ids in row["options"]),
        ]
        for row in portfolios.get("conditional_living_award_maxima", [])
    ]


if __name__ == "__main__":
    panels = json.loads(Path(__file__).with_name("panels.json").read_text())
    scored = {}
    for name, panel in panels.items():
        actual = run(panel)
        scored[name] = {
            "actual": actual,
            "matches": sum(row in actual for row in panel["expected"]),
            "expected_count": len(panel["expected"]),
            "exact": actual == panel["expected"],
        }
    print(json.dumps(scored, indent=2))
