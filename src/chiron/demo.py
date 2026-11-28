from datetime import datetime
from pathlib import Path

from .core import Evidence, EvidenceStatus, Health, Question, Record, Requirement, Scan, Source
from .service import Chiron

DEMO_NOW = "2026-11-28T06:00:00+00:00"


def seed(chiron: Chiron) -> dict:
    university = Source(
        "demo:university",
        "합성대학교",
        "university",
        "https://university.example.org/notices",
        "demo",
        "demo-university",
        True,
    )
    employer = Source(
        "demo:employer",
        "합성채용기관",
        "external",
        "https://employer.example.org/opportunities",
        "demo",
        official=True,
    )
    electrical = "https://university.example.org/notice/1001"
    media = "https://employer.example.org/notice/2001"
    lab = Record(
        "1001",
        electrical,
        "전력 계통 인턴십",
        ("internship",),
        electrical,
        {
            "deadline_at": Evidence(
                "2026-12-11T08:00:00+00:00",
                electrical,
                "모집 일정",
                "fixture",
                EvidenceStatus.VERIFIED,
                "datetime",
            ),
            "eligibility": Evidence(
                "재학생", electrical, "지원 자격", "fixture", EvidenceStatus.VERIFIED
            ),
        },
        (Requirement("enrollment", "enrolled"),),
        True,
        (
            Question(
                "demo-1",
                "전력 프로젝트에서 맡았던 역할을 설명해 주세요.",
                500,
                "characters",
                "fixture",
                electrical,
            ),
        ),
    )
    editorial = Record(
        "2001",
        media,
        "디자인 포트폴리오 챌린지",
        ("competition",),
        media,
        {
            "deadline_at": Evidence(
                "2026-12-11", media, "마감일", "fixture", EvidenceStatus.VERIFIED, "date"
            ),
        },
    )
    scans = [
        Scan(
            source,
            Health.WORKING,
            DEMO_NOW,
            (item,),
            window="fixture listing page",
            page_limit=1,
            pages_scanned=1,
            items_seen=1,
            listing_parsed=True,
            mode="fixture",
        )
        for source, item in ((university, lab), (employer, editorial))
    ]
    chiron.public.apply(scans)
    return {"energy": lab.key, "media": editorial.key}


def run(data_dir: Path) -> dict:
    chiron = Chiron(data_dir)
    opportunities = seed(chiron)
    a, b = [chiron.memory.create_account()["token"] for _ in range(2)]
    chiron.memory.put_profile(
        a,
        {
            "major": "전력",
            "enrollment": "enrolled",
            "preferred_categories": ["internship"],
            "skills": ["Python"],
        },
    )
    experience = chiron.memory.put_experience(
        a,
        {
            "title": "전력 데이터 분석",
            "action": "Python으로 측정 데이터 120건을 정리했습니다.",
            "team_result": "팀은 공용 대시보드 1개를 완성했습니다.",
            "tags": ["전력"],
            "status": "user_confirmed",
            "evidence_ref": "합성 실습 기록",
        },
    )
    chiron.memory.put_profile(
        b, {"major": "디자인", "enrollment": "graduated", "preferred_categories": ["competition"]}
    )
    reopened = Chiron(data_dir)
    clock = datetime.fromisoformat(DEMO_NOW)
    energy = reopened.recommendations(a, clock=clock)
    media = reopened.recommendations(b, clock=clock)
    draft = reopened.prepare(
        a, opportunities["energy"], question_id="demo-1", experience_ids=[experience["id"]]
    )
    application = reopened.application(a, opportunities["energy"], clock=clock)
    return {
        "mode": "fixture",
        "as_of": DEMO_NOW,
        "public_titles": [item["title"] for item in reopened.public.search()["items"]],
        "profiles": {
            label: [
                {
                    "title": item["opportunity"]["title"],
                    "eligibility": item["eligibility"]["status"],
                    "reasons": item["reasons"],
                }
                for item in result["items"]
            ]
            for label, result in (("engineering", energy), ("design", media))
        },
        "draft": draft,
        "schedule": application["schedule"] | {"as_of": DEMO_NOW},
    }
