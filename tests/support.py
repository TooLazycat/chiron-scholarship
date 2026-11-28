from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from chiron.core import Evidence, EvidenceStatus, Health, Record, Scan, Source
from chiron.service import Chiron

BASE_TIME = "2026-11-28T06:00:00+00:00"
LATER = "2026-11-28T07:00:00+00:00"
HOST = "public.example.org"
HOME = f"https://{HOST}/board"
F = Path(__file__).resolve().parent / "fixtures"


class WorkspaceTest(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory(prefix="chiron-test-")
        self.addCleanup(self.tmp.cleanup)
        self.location = Path(self.tmp.name)
        self.chiron = Chiron(self.location)
        self.store = self.chiron.public


def source(key="campus"):
    return Source(key, "대학교", "university", HOME, "board-rule", "campus", True)


def scan(*items, publisher=None, observed=BASE_TIME, mode="fixture"):
    return Scan(
        publisher or source(),
        Health.WORKING,
        observed,
        items,
        window="fixed board page",
        page_limit=1,
        pages_scanned=1,
        items_seen=len(items),
        listing_parsed=True,
        mode=mode,
    )


def notice(item="101", *, title="모집 공고", deadline=None, status=EvidenceStatus.VERIFIED):
    url = f"{HOME}/{item}"
    evidence = {}
    if deadline:
        precision = "datetime" if "T" in deadline else "date"
        evidence["deadline_at"] = Evidence(
            deadline,
            url,
            "공식 접수 마감일",
            "fixture",
            status,
            precision,
        )
    return Record(item, url, title, ("general",), url, evidence)
