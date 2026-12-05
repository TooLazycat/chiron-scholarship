from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from chiron.career_memory import CareerMemory, LinkedCareerAccount
from chiron.core import ChironError, digest
from chiron.master_portfolio import MasterPortfolio
from chiron.requirement_tracking import TrackingStore, history_for_owner


class RequirementTrackingTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.memory = CareerMemory(self.root / "data")
        account = self.memory.create_account()
        self.owner = account["token"]
        self.account_id = account["account_id"]
        self.other = self.memory.create_account()["token"]
        self.store = TrackingStore(self.memory)
        self.revision = digest("공고 원본")
        self.args = ("notice-a", self.revision, "req-a")
        self.requirement = {"id": "req-a", "kind": "reference", "description": "학과장 추천서 필수"}
        self.portfolio = MasterPortfolio(self.memory)

    def put(self, state, expected_version, **extra):
        return self.store.put(
            self.owner,
            *self.args,
            state,
            confirmed=True,
            expected_version=expected_version,
            **extra,
        )

    def source(self, text, *, version=0):
        path = self.root / "증빙.txt"
        path.write_text(text, encoding="utf-8")
        self.portfolio.import_file(
            self.owner,
            path,
            kind="credentials",
            source_id="letter",
            expected_version=version,
        )
        return next(
            f
            for f in self.portfolio.inventory(self.owner)["facts"]
            if f["quote"] == "학과장 추천서 발급 상태: 발급 완료"
        )

    def test_revisions_scope_expiration_and_cascade(self):
        for v, state in enumerate(("not_started", "in_progress", "user_confirmed")):
            record = self.put(state, v, valid_until="2026-12-01")
            self.assertEqual(record["version"], v + 1)
        self.assertEqual(self.put("user_confirmed", 3, valid_until="2026-12-01")["version"], 3)
        for day, expected in [("2026-12-01", "user_confirmed"), ("2026-12-02", "expired")]:
            rows = self.store.current(self.owner, *self.args[:2], as_of=day)
            self.assertEqual(rows["req-a"]["state"], expected)
        self.assertFalse(self.store.current(self.other, *self.args[:2]))
        self.assertFalse(self.store.current(self.owner, "notice-b", self.revision))
        stale = self.store.current(self.owner, "notice-a", digest("정정"))["req-a"]
        self.assertEqual(
            (stale["state"], stale["recorded_state"]), ("requires_reverification", "user_confirmed")
        )
        with self.assertRaises(ChironError):
            self.put("rejected", 0)
        for v, state in enumerate(("rejected", "requires_reverification", "expired"), start=3):
            self.assertEqual(self.put(state, v)["recorded_state"], state)
        with self.memory.db.transaction() as conn:
            self.assertEqual(
                [r["version"] for r in history_for_owner(conn, self.account_id)], list(range(1, 7))
            )
        self.memory.delete_account(self.owner)
        with self.memory.db.transaction() as conn:
            self.assertFalse(history_for_owner(conn, self.account_id))

    def test_confirmation_permissions_and_application_identity(self):
        with self.assertRaises(ChironError):
            self.store.put(self.owner, *self.args, "user_confirmed", expected_version=0)
        with self.memory.db.transaction(write=True) as conn:
            for key, notice in (("application", "notice-a"), ("other", "notice-b")):
                conn.execute(
                    "INSERT INTO copilot_applications VALUES(?,?,1,'DISCOVERED','2026-01-01',json_object('opportunity_id',?))",
                    (self.account_id, key, notice),
                )
        self.put("in_progress", 0, application_id="application")
        self.assertFalse(self.store.current(self.owner, *self.args[:2]))
        with self.assertRaises(ChironError):
            self.put("user_confirmed", 0, application_id="other")
        with self.assertRaises(ChironError):
            self.store.current(self.other, *self.args[:2], application_id="application")
        keypath = self.root / "client"
        self.memory.grant_client(self.owner, "client", "read_write", keypath)
        for token in (LinkedCareerAccount(self.account_id), keypath.read_text().strip()):
            with self.assertRaises(ChironError):
                self.store.current(token, *self.args[:2])

    def test_application_inherits_only_notice_wide_nomination_with_independent_revision(self):
        with self.memory.db.transaction(write=True) as conn:
            for key in ("first", "second"):
                conn.execute(
                    "INSERT INTO copilot_applications VALUES(?,?,1,'DISCOVERED','2026-01-01',json_object('opportunity_id','notice-a'))",
                    (self.account_id, key),
                )
        requirement = {
            "id": "req-a",
            "stage": "eligibility",
            "kind": "nomination",
            "mandatory": True,
        }
        self.put("user_confirmed", 0, requirement=requirement)
        self.store.put(
            self.owner,
            "notice-a",
            self.revision,
            "letter",
            "in_progress",
            confirmed=True,
            expected_version=0,
            requirement={
                "id": "letter",
                "stage": "application",
                "kind": "document",
                "mandatory": True,
            },
        )
        inherited = self.store.current(self.owner, *self.args[:2], application_id="first")
        self.assertEqual(set(inherited), {"req-a"})
        self.assertEqual(
            (
                inherited["req-a"]["state"],
                inherited["req-a"]["version"],
                inherited["req-a"]["inherited_version"],
            ),
            ("user_confirmed", 0, 1),
        )
        self.put("requires_reverification", 0, application_id="first", requirement=requirement)
        second = self.store.current(self.owner, *self.args[:2], application_id="second")
        self.assertEqual(second["req-a"]["state"], "user_confirmed")
        self.assertEqual(
            self.store.current(self.owner, *self.args[:2], application_id="first")["req-a"][
                "state"
            ],
            "requires_reverification",
        )

    def evidence(self, fact, **options):
        return self.put(
            "evidence_verified",
            0,
            evidence_fact_id=fact["id"],
            evidence_fact_version=fact["version"],
            requirement=self.requirement,
            **options,
        )

    def test_direct_evidence_owner_review_and_revocation(self):
        text = "공고 URL: https://example.org/notice/1\n학과장 추천서 발급 상태: 발급 완료\n"
        fact = self.source(text)
        options = {"official_url": "https://example.org/notice/1"}
        with self.assertRaises(ChironError):
            self.evidence(fact, **options)
        confirmed = self.portfolio.review_fact(
            self.owner, fact["id"], status="user_confirmed", expected_version=1
        )
        with self.assertRaises(ChironError):
            self.evidence(confirmed, official_url="https://example.org/notice/2")
        self.assertEqual(self.evidence(confirmed, **options)["state"], "evidence_verified")
        self.portfolio.review_fact(self.owner, fact["id"], status="revoked", expected_version=2)
        row = self.store.current(self.owner, *self.args[:2])["req-a"]
        self.assertEqual(
            (row["state"], row["reason"]), ("requires_reverification", "evidence_revision_changed")
        )

    def test_mixed_documents_and_replaced_evidence(self):
        positive = "학과장 추천서 발급 상태: 발급 완료\n"
        text = "공고 ID: notice-a\n" + positive
        for v, reject in enumerate(("공고 ID: notice-b\n", "학과장 추천서 발급 상태: 취소\n", "")):
            fact = self.source(text + reject, version=v)
            confirmed = self.portfolio.review_fact(
                self.owner, fact["id"], status="user_confirmed", expected_version=1
            )
            if reject:
                with self.assertRaises(ChironError):
                    self.evidence(confirmed)
            else:
                self.assertEqual(self.evidence(confirmed)["state"], "evidence_verified")
        self.source("공고 ID: notice-b\n" + positive, version=3)
        self.assertEqual(
            self.store.current(self.owner, *self.args[:2])["req-a"]["state"],
            "requires_reverification",
        )
