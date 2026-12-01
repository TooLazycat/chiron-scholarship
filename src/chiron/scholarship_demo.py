"""Clearly labelled scholarship scenarios for the local competition rehearsal."""

from dataclasses import replace
from datetime import datetime, timedelta

from .collectors.extraction import extract_detail
from .core import KST, Health, Question, Record, Scan, Source

CLOCK = datetime.fromisoformat("2026-12-01T09:00:00+00:00")
ACADEMICS = (
    "직전 학기 평점 (4.5 만점) 3.0 이상이며 12학점 이상을 이수한 재학생 중 "
    "2027학년도 1학기 학자금 지원구간 5구간 이하이거나 다자녀 가구에 해당하는 학생."
)
PROFILE = {
    "major": "산업공학",
    "year": 3,
    "education_level": "undergraduate",
    "enrollment": "enrolled",
}
FINANCIAL = {
    "gpa": {"previous_term": {"value": "3.5", "scale": "4.5"}},
    "credits": {"previous_term": 15},
    "aid_bracket": {"value": 4, "term": "2027-1"},
    "residence": {"region": "대전광역시"},
    "prior_awards": [],
    "work_available": True,
    "support_goal": "living",
}
SOURCE = Source(
    "fixture:campus-support",
    "합성 대학 지원 시연",
    "external",
    "https://support.example.org/notices",
    "fixture",
    official=True,
)


def seed_scholarship_demo(chiron, *, clock=CLOCK) -> dict:
    day = clock.astimezone(KST).date()
    starts, closes = day - timedelta(days=7), day + timedelta(days=26)
    common = [f"신청기간: {starts} 09:00 ~ {closes} 18:00"]
    cases = {
        "living": (
            "[합성] 생활비 지원사업",
            "financial_support",
            [
                *common,
                f"지원 자격: {ACADEMICS}",
                "지원 용도: 생활비",
                "지원 금액: 1회 70만원",
                "중복 수혜: 가능",
                "지급 예정일: 2027.1.12",
                "신청 방법: 시연 대학 온라인 신청",
                "제출 서류: 재학증명서 및 학업계획서",
            ],
            True,
        ),
        "missing": (
            "[합성] 외부 동문 장학금",
            "scholarship",
            [
                *common,
                "지원 자격: 2027학년도 1학기 학자금 지원구간 2구간 이하 또는 다자녀 가구",
                "장학금액: 학기당 최대 150만원",
                "중복 수혜: 일부 장학금과 중복 불가",
            ],
            True,
        ),
        "work": (
            "[합성] 교내 근로장학생",
            "student_work",
            [
                *common,
                "지원 자격: 재학생",
                "근로 시급: 12,000원",
                "근로 가능 시간: 주 최대 12시간",
                "첫 급여일: 2027.1.20",
                "근무 기간: 2027.1.5 ~ 2027.2.21",
            ],
            True,
        ),
        "excluded": (
            "[합성] 학년 제한 장학금",
            "scholarship",
            [*common, "지원 자격: 1학년 재학생", "장학금액: 200만원"],
            True,
        ),
        "loan": (
            "[합성] 생활비 대출",
            "student_loan",
            [
                *common,
                "지원 자격: 재학생",
                "지원 금액: 최대 100만원",
                "상환 조건: 대출 계약에 따름",
            ],
            True,
        ),
    }
    records = {}
    for key, (title, category, lines, complete) in cases.items():
        url = SOURCE.listing_url + "/" + key
        item = Record(key, url, title, (category,), url)
        text = "\n".join([title, *lines])
        result = extract_detail(item, text, source=SOURCE, content_type="text/plain")
        questions = (
            (
                Question(
                    "study",
                    "학업 계획과 관련 활동에서 맡은 역할을 500자 이내로 작성하세요.",
                    500,
                    "characters",
                    "fixture",
                ),
            )
            if key == "living"
            else ()
        )
        records[key] = replace(result.record, requirements_complete=complete, questions=questions)
    chiron.public.apply(
        [
            Scan(
                SOURCE,
                Health.WORKING,
                clock.isoformat(),
                tuple(records.values()),
                window="synthetic scholarship rehearsal",
                page_limit=1,
                pages_scanned=1,
                items_seen=len(records),
                listing_parsed=True,
                details_checked=len(records),
                mode="fixture",
            )
        ]
    )
    return {key: record.key for key, record in records.items()}
