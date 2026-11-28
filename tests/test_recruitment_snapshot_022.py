import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from chiron import recruitment_snapshot as snapshot
from chiron.core import ChironError, EvidenceStatus, Record, Source
from chiron.opportunities import OpportunityStore
from chiron.sample import SAMPLE_IDENTITY, initialize


class RecruitmentSnapshotTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = json.loads(snapshot.snapshot_file().read_text(encoding="utf-8"))
        cls.scans = snapshot.scans_from_bundle(cls.bundle)
        cls.source = Source(
            "test", "테스트", "external", "https://sample.example/jobs", "static", official=True
        )
        cls.item = Record("7", "https://sample.example/jobs/7", "2026년 대학생 공모전")

    def test_snapshot_has_individually_timed_official_safe_excerpts(self):
        self.assertEqual(
            hashlib.sha256(snapshot.snapshot_file().read_bytes()).hexdigest(),
            snapshot.BUNDLE_SHA256,
        )
        self.assertEqual(len(self.scans), len(self.bundle["records"]))
        self.assertGreaterEqual(len(self.scans), 100)
        ids = set()
        for scan, row in zip(self.scans, self.bundle["records"], strict=True):
            rec = scan.records[0]
            self.assertTrue(scan.source.owns(rec.official_url))
            self.assertEqual(scan.details_checked, 1)
            self.assertEqual(scan.pages_scanned, 0)
            self.assertFalse(scan.listing_parsed)
            self.assertEqual(scan.mode, "live_snapshot")
            self.assertTrue(scan.truncated)
            self.assertEqual(rec.evidence["title"].status, EvidenceStatus.VERIFIED)
            self.assertGreater(len(rec.evidence), 1)
            self.assertEqual(row["availability_state"], "unverified")
            self.assertFalse(rec.requirements_complete)
            ids.add(snapshot.publisher_identity(rec.official_url))
            tokens = 0
            for field in ("recruitment_span", "eligibility_span", "deadline_span"):
                if row[field]:
                    text, _locator = snapshot.excerpt(row, field)
                    tokens += len(text.split())
                    self.assertNotRegex(text, snapshot.PRIVATE)
            self.assertLessEqual(tokens, 25)
            self.assertTrue(all(x.quote and x.content_sha256 for x in rec.evidence.values()))
            if "eligibility" in rec.evidence:
                self.assertEqual(rec.evidence["eligibility"].status, EvidenceStatus.PARTIAL)
        self.assertEqual(len(ids), len(self.scans))

    def test_date_roles_precision_minutes_and_conditional_ranges(self):
        def parsed(text):
            claim = snapshot.deadline_evidence(self.item, self.source, text)
            return (claim.value, claim.precision) if claim else None

        self.assertEqual(
            parsed("모집 기간 2026.8.4 ~ 2026.8.31 (10:00)"),
            ("2026-08-31T01:00:00+00:00", "datetime"),
        )
        self.assertEqual(parsed("원서 접수 - 접수기간 : 2026.8.4 ~ 8.31."), ("2026-08-31", "date"))
        self.assertEqual(
            parsed("신청기한 '26. 8. 31.(월) 24:00"), ("2026-08-31T15:00:00+00:00", "datetime")
        )
        for text in (
            "접수 마감일 이후 장학생은 2026년 3월 1일 취업한 자",
            "접수 기간 2026.8.4 ~ 선착순 마감",
            "모집 기간 2026.8.4 ~ 9.",
            "교육기간 2026.8.4~2026.9.1",
            "신청 기한 8월 31일",
        ):
            with self.subTest(text=text):
                self.assertIsNone(parsed(text))

    def test_proof_preserves_incumbent_history_and_second_run(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            initialize(path)
            store = OpportunityStore(path)
            with store.db.transaction() as conn:
                ids = tuple(
                    row[0] for row in conn.execute("SELECT id FROM opportunities ORDER BY id")
                )
            self.assertEqual(len(ids), SAMPLE_IDENTITY[0])
            before = {key: store.get(key, history=True) for key in ids}
            first = snapshot.import_snapshot(path)
            after = {key: store.get(key, history=True) for key in ids}
            self.assertEqual(first["inserted"], len(self.scans))
            self.assertEqual(before, after)
            with store.db.transaction() as conn:
                sizes = [
                    conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                    for table in ("scans", "observations", "observation_versions", "opportunities")
                ]
                self.assertEqual(conn.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            second = snapshot.import_snapshot(path)
            self.assertEqual(second["inserted"], 0)
            self.assertEqual(second["existing_preserved"], len(self.scans))
            with store.db.transaction() as conn:
                self.assertEqual(
                    sizes,
                    [
                        conn.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]
                        for table in (
                            "scans",
                            "observations",
                            "observation_versions",
                            "opportunities",
                        )
                    ],
                )
            for scan in self.scans:
                item = store.get(scan.records[0].key, history=True)
                self.assertEqual(item["modes"], ["live_snapshot"])
                self.assertEqual(item["evidence"]["title"]["observed_at"], scan.observed_at)
                self.assertEqual(item["freshness"]["checked_live_for_this_request"], False)
                self.assertEqual(
                    item["evidence"]["opportunity_status"]["status"], EvidenceStatus.UNVERIFIED
                )
                self.assertFalse(item["requirements_complete"])

    def test_freeze_tamper_and_concurrent_inserts(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}):
                with self.assertRaises(ChironError) as ctx:
                    snapshot.import_snapshot(path)
                self.assertEqual(ctx.exception.code, "FROZEN")
            with (
                patch.object(snapshot, "BUNDLE_SHA256", "0" * 64),
                self.assertRaisesRegex(ValueError, "digest"),
            ):
                snapshot.import_snapshot(path)
            self.assertFalse((path / "public.sqlite3").exists())
            OpportunityStore(path)
            with ThreadPoolExecutor(max_workers=2) as workers:
                res = list(workers.map(snapshot.import_snapshot, [path, path]))
            self.assertEqual(sorted(r["inserted"] for r in res), [0, len(self.scans)])
            self.assertFalse((path / "private.sqlite3").exists())

    def test_paging_identity_and_private_excerpts(self):
        base = "https://sesac.seoul.kr/sesac/course/offline/courseDetail.do?crsSn=412"
        self.assertEqual(
            snapshot.publisher_identity(base), snapshot.publisher_identity(base + "&cPage=3")
        )
        self.assertNotEqual(
            snapshot.publisher_identity(base), snapshot.publisher_identity(base + "0")
        )
        bad = {"test": {"text": "지원자 연락처 010-0000-0000", "first_line": 2, "last_line": 2}}
        with self.assertRaisesRegex(ValueError, "personal"):
            snapshot.excerpt(bad, "test")


if __name__ == "__main__":
    unittest.main()
