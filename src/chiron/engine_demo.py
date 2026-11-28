"""Run the complete collection and repair path with a reproducible synthetic university."""

from datetime import datetime
from html import escape
from pathlib import Path

from .collection_admin import Capture
from .collection_jobs import CollectionJobs
from .collectors.discovery import auto_develop
from .directory import UniversityDirectory
from .service import Chiron

HOME = "https://campus.example.org/"
LISTING = HOME + "announcements"
HOLDOUT = LISTING + "?page=2"
DEMO_CLOCK = "2026-11-28T06:00:00+00:00"
TITLES = (
    "전력 계통 연구 인턴 모집",
    "졸업생 장학금 신청 안내",
    "국제 교류 프로그램 설명회",
    "지역 청년 공모전 참가 모집",
)


def _bundle(changed=False):
    urls = [
        HOME + (f"new/view?articleId={n}" if changed else f"notice/{n}") for n in range(201, 205)
    ]

    def listing(start):
        body = "".join(
            f'<tr><td>{i + 1}</td><td><a href="{urls[i]}">{escape(TITLES[i])}</a></td></tr>'
            for i in range(start, start + 2)
        )
        next_link = f'<a rel="next" href="{HOLDOUT}">다음</a>' if start == 0 else ""
        return f"<main><table><tr><th>번호</th><th>제목</th></tr>{body}</table>{next_link}</main>"

    pages = {
        HOME: f'<nav><a href="{LISTING}">취업 공지사항</a></nav>',
        LISTING: listing(0),
        HOLDOUT: listing(2),
    }
    for url, title in zip(urls, TITLES, strict=True):
        pages[url] = (
            f"<article><h1>{title}</h1><p>접수 마감: 2026년 12월 11일 오후 5시</p>"
            "<p>지원 자격: 재학생</p></article>"
        )
    return Capture(pages)


def run(location: Path) -> dict:
    app = Chiron(location)
    directory = UniversityDirectory(app.public)
    csv = location / "school.csv"
    csv.write_text(
        f"학교명,홈페이지주소,본분교구분명,학교구분명,시도명\n합성대학,{HOME},본교,대학교,서울\n",
        encoding="utf-8",
    )
    directory.import_catalog(csv)
    school = directory.lookup("합성대학")
    capture = _bundle()
    discovery = directory.discover(school, capture)
    source = directory.board(school, discovery, LISTING)
    original = auto_develop(app.public, source, capture, mode="fixture")
    original_version = next(row["version"] for row in original["attempts"] if row["passed"])
    app.public.activate_rule(source.id, original_version)
    clock = datetime.fromisoformat(DEMO_CLOCK).timestamp()
    queue = CollectionJobs(app.public, clock=lambda: clock)
    queue.schedule(
        source.id,
        interval_seconds=60,
        max_pages=2,
        max_details=2,
        mode="fixture",
        repair_policy="activate_validated",
    )
    job = queue.run_one(fetcher_factory=lambda _source: capture, mode="fixture")
    initial = app.public.source_status(source.id)["recent_scans"][0]

    account = app.memory.create_account()["token"]
    app.memory.put_profile(
        account, {"major": "전력", "enrollment": "enrolled", "preferred_categories": ["internship"]}
    )
    recommended = app.recommendations(account, 5, clock=datetime.fromisoformat(DEMO_CLOCK))
    item = app.public.search(keyword=TITLES[0])["items"][0]
    drift = _bundle(changed=True)
    clock += 60
    failed = queue.run_one(fetcher_factory=lambda _source: drift, mode="fixture")
    clock += 2
    followup = queue.run_one(fetcher_factory=lambda _source: drift, mode="fixture")
    repair = queue.status(source.id)["repairs"][0]
    scans = {row["run_id"]: row for row in app.public.source_status(source.id)["recent_scans"]}
    broken, recovered = scans[failed["scan_id"]], scans[followup["scan_id"]]
    new_version = repair["candidate_version"]
    restored = app.public.rollback_rule(source.id, original_version, expected_active=new_version)
    return {
        "mode": "fixture",
        "institution": school["name"],
        "board": source.listing_url,
        "discovered_boards": len(discovery["candidates"]),
        "holdout_method": original["label_basis"],
        "independent_matches": original["attempts"][-1]["precision_hits"],
        "scheduled_job_state": job["state"],
        "scheduled_scan": initial,
        "deadline": item["evidence"]["deadline_at"],
        "recommended_titles": [x["opportunity"]["title"] for x in recommended["items"]],
        "failed_scan": {"status": broken["status"], "code": broken["failure_code"]},
        "repair": {
            "diagnosis": repair["report"]["trigger"],
            "policy": repair["policy"],
            "validated": repair["state"] == "activated",
            "followup_state": repair["followup_state"],
            "followup_scan_id": repair["followup_scan_id"],
            "reused_records": recovered["items_stored"],
            "parsed_details": recovered["details_checked"],
        },
        "rollback_restored": restored["version"] == original_version,
    }
