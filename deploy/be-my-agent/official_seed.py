"""Seed two independently checked Korean Scholarship Foundation facts snapshots."""

from urllib.parse import parse_qs, urlsplit

from chiron.core import Evidence, EvidenceStatus, Health, Record, Scan, Source

SOURCE_ID = "snapshot:kosaf:20261204"
LISTING_URL = "https://www.kosaf.go.kr/ko/notice.do"
OBSERVED_AT = "2026-12-04T18:58:00+09:00"
STARTS_AT = "2026-11-24T09:00:00+09:00"
DEADLINE_AT = "2027-01-07T18:00:00+09:00"
DOCUMENTS_DEADLINE_AT = "2027-01-14T18:00:00+09:00"
METHOD = "official-date-and-link-snapshot"

OFFICIAL_FACTS = {
    LISTING_URL + "?mode=view&seqNo=21507": {
        "title": "2027학년도 1학기 국가근로장학금 1차 신청",
        "category": "student_work",
        "eligibility": "2027년 국가근로장학사업 참여 대학 소속 학생이 신청할 수 있습니다. 대학별 참여와 추가 요건은 재단 안내에서 확인해야 합니다.",
        "documents_deadline_at": DOCUMENTS_DEADLINE_AT,
        "published_at": "2026-11-19",
        "observed_at": OBSERVED_AT,
    },
    LISTING_URL + "?mode=view&seqNo=21508": {
        "title": "2027학년도 1학기 국가장학금 1차 신청",
        "category": "scholarship",
        "eligibility": "편입생, 재입학생, 복학생, 신입생과 재학생이 1차 신청 대상에 포함됩니다. 장학금 수혜 판정은 재단 심사 기준을 확인해야 합니다.",
        "documents_deadline_at": DOCUMENTS_DEADLINE_AT,
        "published_at": "2026-11-20",
        "observed_at": OBSERVED_AT,
    },
}


def seed_official(chiron):
    """Write the dated, partial public snapshot and return its two record IDs."""
    source = Source(
        SOURCE_ID,
        "한국장학재단 공식 공고 2건 스냅샷 (2026-12-04)",
        "external",
        LISTING_URL,
        "official_web_reader",
        official=True,
    )
    records = {}
    for url, facts in OFFICIAL_FACTS.items():
        sequence = parse_qs(urlsplit(url).query)["seqNo"][0]
        records[sequence] = Record(
            sequence,
            url,
            facts["title"],
            (facts["category"],),
            url,
            evidence={
                "title": Evidence(
                    facts["title"], url, "공지 제목", METHOD, EvidenceStatus.VERIFIED
                ),
                "published_at": Evidence(
                    facts["published_at"], url, "게시일", METHOD, EvidenceStatus.VERIFIED, "date"
                ),
                "starts_at": Evidence(
                    STARTS_AT, url, "학생 신청 기간", METHOD, EvidenceStatus.VERIFIED, "datetime"
                ),
                "deadline_at": Evidence(
                    DEADLINE_AT, url, "학생 신청 기간", METHOD, EvidenceStatus.VERIFIED, "datetime"
                ),
                "documents_deadline_at": Evidence(
                    facts["documents_deadline_at"],
                    url,
                    "서류 제출 및 가구원 동의 기간",
                    METHOD,
                    EvidenceStatus.VERIFIED,
                    "datetime",
                ),
                "eligibility": Evidence(
                    facts["eligibility"],
                    url,
                    "신청 대상과 가능 대학",
                    METHOD,
                    EvidenceStatus.PARTIAL,
                ),
            },
        )
    chiron.public.apply(
        [
            Scan(
                source,
                Health.PARTIAL,
                OBSERVED_AT,
                tuple(records.values()),
                window="한국장학재단 공식 상세 페이지 2건에 한해 확인한 2026-12-04 스냅샷",
                items_seen=len(records),
                details_checked=len(records),
                warnings=("접수 여부와 추가 요건은 한국장학재단 원문에서 다시 확인하세요.",),
                mode="live_snapshot",
            )
        ]
    )
    return {sequence: record.key for sequence, record in records.items()}
