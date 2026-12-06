import os
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from chiron.career_memory import CareerMemory, LinkedCareerAccount
from chiron.core import ChironError, digest
from chiron.eligibility import check_condition, condition_conflicts
from chiron.infrastructure import KINDS, MIGRATIONS, Database, installed_schema_version
from chiron.master_portfolio import MasterPortfolio
from chiron.operations import migrate_personal, verify_backup
from chiron.qualification_access import set_qualification_access
from chiron.qualifications import qualification_match


class QualificationRecords(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.memory = CareerMemory(self.root / "account")
        self.account = self.memory.create_account()
        self.owner = self.account["token"]

    def put(self, key, kind, name, details=None, *, version=0, **fields):
        return self.memory.put_qualification_record(
            self.owner,
            key,
            {"kind": kind, "name": name, "details": details or {}} | fields,
            confirmed=True,
            expected_version=version,
        )

    def compare(self, kind, value, **rule):
        return check_condition(
            {"kind": kind, "value": value} | rule, self.memory.decision_profile_for(self.owner)
        )

    def test_training_partial_portfolio_conflict_expiry_and_versions(self):
        self.assertEqual(self.compare("training", "안전교육"), "unknown")
        self.put(
            "safety",
            "training",
            "안전교육",
            {
                "provider": "합성기관",
                "completion_date": "2025-08-12",
                "hours": 24,
                "certificate": "교육수료증",
            },
        )
        self.assertEqual(self.compare("training", "안전교육"), "met")
        self.assertEqual(self.compare("training", "응급처치"), "unknown")
        duplicate = self.put("safety-2", "training", "안전교육", status="absent")
        self.assertEqual(duplicate["effective_status"], "conflicting")
        self.assertTrue(
            condition_conflicts(
                {"kind": "training", "value": "안전교육"},
                self.memory.decision_profile_for(self.owner),
            )
        )
        self.assertEqual(self.compare("training", "안전교육"), "unknown")
        with self.assertRaises(ChironError):
            self.put("safety-2", "training", "안전교육", status="withdrawn")
        self.put("safety-2", "training", "안전교육", version=1, status="withdrawn")
        self.assertEqual(self.compare("training", "안전교육"), "met")
        rows = self.memory.qualification_records(self.owner, as_of="2025-08-10")["records"]
        self.assertEqual(
            qualification_match(rows, "training", "안전교육", as_of="2025-08-10")["status"],
            "unknown",
        )
        self.put(
            "exam",
            "language_score",
            "TOEIC",
            {"value": 700, "scale": 990, "tested_on": "2023-01-01"},
            valid_until="2025-01-01",
        )
        self.assertEqual(self.compare("language_score", 600, test="TOEIC", op="gte"), "unknown")
        now_rows = self.memory.qualification_records(self.owner, as_of="2025-01-02")["records"]
        self.assertEqual(
            next(r for r in now_rows if r["id"] == "exam")["effective_status"], "expired"
        )

    def test_scholarship_event_and_term_are_not_an_exhaustive_receipt_inventory(self):
        detail = {
            "term": "2026-1",
            "category": "living",
            "amount": 250000,
            "restrictions": ["타 장학금 중복 조건은 공고별로 확인"],
        }
        for index, state in enumerate(
            ("applied", "selected", "withdrawn", "cancelled", "received")
        ):
            self.put(
                "aid", "scholarship", "합성 장학금", detail | {"award_status": state}, version=index
            )
            expected = "met" if state == "received" else "unknown"
            self.assertEqual(self.compare("prior_award", "합성 장학금", term="2026-1"), expected)
            self.assertEqual(self.compare("prior_award_type", "living", term="2026-1"), expected)
        self.assertEqual(self.compare("prior_award", "다른 장학금", term="2026-1"), "unknown")
        self.assertEqual(self.compare("prior_award", "합성 장학금", term="2026-2"), "unknown")
        self.put(
            "receipt-2",
            "scholarship",
            "합성 장학금",
            detail | {"category": "tuition", "award_status": "received"},
        )
        self.assertEqual(self.compare("prior_award_type", "living", term="2026-1"), "unknown")
        self.put("not-received", "scholarship", "다른 장학금", {"term": "2026-1"}, status="absent")
        self.assertEqual(self.compare("prior_award", "다른 장학금", term="2026-1"), "unmet")

    def test_academic_observations_do_not_cross_terms_scales_or_periods(self):
        self.put(
            "spring",
            "gpa",
            "학점",
            {"term": "2026-1", "period": "previous_term", "value": "3.2", "scale": "4.5"},
        )
        self.put(
            "fall",
            "gpa",
            "학점",
            {"term": "2026-2", "period": "previous_term", "value": "2.8", "scale": "4.5"},
        )
        for term, scale, period, expected in [
            ("2026-1", "4.5", "previous_term", "met"),
            ("2026-2", "4.5", "previous_term", "unmet"),
            ("2025-1", "4.5", "previous_term", "unknown"),
            ("2026-1", "4.3", "previous_term", "unknown"),
            ("2026-1", "4.5", "cumulative", "unknown"),
        ]:
            self.assertEqual(
                self.compare("gpa", "3.0", term=term, scale=scale, period=period, op="gte"),
                expected,
            )
        self.assertEqual(
            self.compare("gpa", "3.0", scale="4.5", period="previous_term", op="gte"), "unknown"
        )
        with self.assertRaises(ValueError):
            self.put(
                "gpa-invalid",
                "gpa",
                "학점",
                {"term": "2026-1", "period": "cumulative", "value": 4.6, "scale": 4.5},
            )

    def test_scope_consent_cross_account_revocation_and_cleanup(self):
        location = self.root / "client"
        self.memory.grant_client(self.owner, "named", "read_write", location)
        token = location.read_text().strip()
        private = {"kind": "declaration", "name": " citizenship ", "details": {"value": ["CA"]}}
        with self.assertRaises(ValueError):
            self.memory.put_qualification_record(
                self.owner, "secret", private, confirmed=True, expected_version=0
            )
        with self.assertRaises(ChironError):
            self.memory.qualification_records(token)
        set_qualification_access(self.memory, self.owner, "named", "write")
        with self.assertRaises(ChironError):
            self.memory.put_qualification_record(
                token,
                "secret",
                private,
                confirmed=True,
                expected_version=0,
                consent_fields=["citizenship"],
            )
        self.memory.put_qualification_record(
            self.owner,
            "secret",
            private,
            confirmed=True,
            expected_version=0,
            consent_fields=["citizenship"],
        )
        self.assertFalse(self.memory.qualification_records(token)["records"])
        other = self.memory.create_account()["token"]
        self.assertFalse(self.memory.qualification_records(other)["records"])
        self.assertNotIn("CA", str(self.memory.export(self.owner)))
        with self.assertRaises(ChironError):
            self.memory.qualification_records(LinkedCareerAccount(self.account["account_id"]))
        with self.assertRaises(ValueError):
            self.put(
                "secret",
                "declaration",
                "citizenship",
                version=1,
                status="withdrawn",
                evidence_ref="기존 민감 자료",
            )
        self.put("secret", "declaration", "citizenship", version=1, status="withdrawn")
        with self.memory.db.transaction() as conn:
            self.assertFalse(
                any("CA" in r[0] for r in conn.execute("SELECT fields FROM qualification_records"))
            )
        self.memory.delete_account(self.owner)
        with self.memory.db.transaction() as conn:
            self.assertFalse(conn.execute("SELECT 1 FROM qualification_records").fetchone())

    def test_portfolio_withdrawal_invalidates_link_without_rewriting_the_record(self):
        portfolio = MasterPortfolio(self.memory)
        text = self.root / "경험.md"
        text.write_text("# 합성 장비 점검\n행동: 계측값을 검산했습니다.\n", encoding="utf-8")
        portfolio.import_file(self.owner, text, kind="portfolio")
        fact = next(f for f in portfolio.inventory(self.owner)["facts"] if f["field"] == "action")
        confirmed = portfolio.review_fact(
            self.owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
        )
        link = {"id": fact["id"], "version": confirmed["version"]}
        row = self.put(
            "job", "experience", "장비 점검", {"role": "계측값 검산"}, evidence_fact=link
        )
        self.assertTrue(row["evidence_current"])
        client_file = self.root / "assistant-client"
        self.memory.grant_client(self.owner, "assistant", "read_write", client_file)
        set_qualification_access(self.memory, self.owner, "assistant", "write")
        with self.assertRaises(ChironError):
            self.memory.put_qualification_record(
                client_file.read_text().strip(),
                "job",
                {"kind": "experience", "name": "장비 점검", "status": "withdrawn"},
                expected_version=1,
                confirmed=True,
            )
        portfolio.review_fact(
            self.owner, fact["id"], status="revoked", expected_version=confirmed["version"]
        )
        current = self.memory.qualification_records(self.owner)["records"][0]
        self.assertEqual((current["effective_status"], current["version"]), ("unknown", 1))
        self.assertFalse(current["evidence_current"])


class QualificationMigration(TestCase):
    def test_published_schema_backup_and_grants_with_no_implicit_permissions(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            data = root / "data"
            Database(data, "public")
            path = data / "private.sqlite3"
            path.touch(mode=0o600)
            owner, reader = "O" * 43, "R" * 43
            with closing(sqlite3.connect(path)) as db, db:
                for i in range(1, 8):
                    db.executescript((MIGRATIONS / f"private_{i:03}.sql").read_text())
                db.execute(f"PRAGMA application_id={KINDS['private']}")
                db.execute("PRAGMA user_version=7")
                db.execute("INSERT INTO accounts VALUES ('existing',?)", (digest(owner),))
                db.execute("INSERT INTO profiles VALUES ('existing',1,?)", ('{"major":"기계"}',))
                db.execute(
                    "INSERT INTO local_client_grants VALUES ('existing','reader','read_only',?)",
                    (digest(reader),),
                )
            original = path.read_bytes()
            with self.assertRaisesRegex(ChironError, "local-migrate"):
                CareerMemory(data)
            self.assertEqual(path.read_bytes(), original)
            destination = root / "backup"
            report = migrate_personal(data, destination)
            self.assertEqual(report["private_schema_version"], installed_schema_version("private"))
            self.assertTrue(verify_backup(destination)["ok"])
            with closing(sqlite3.connect(destination / "private.sqlite3")) as backup:
                self.assertEqual(backup.execute("PRAGMA user_version").fetchone()[0], 7)
            memory = CareerMemory(data)
            self.assertEqual(memory.profile(reader)["profile"], {"major": "기계", "version": 1})
            self.assertEqual(memory.local_access(reader), "read_only")
            self.assertFalse(memory.qualification_records(owner)["records"])
            with self.assertRaises(ChironError):
                memory.qualification_records(reader)
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)


class ScopedFundingHistory(TestCase):
    def test_receipt_holds_the_projected_total_and_selected_only_is_not_a_receipt(self):
        from chiron.scholarship_demo import CLOCK
        from chiron.service import Chiron
        from tests.test_financial_portfolios import seed

        with TemporaryDirectory() as folder:
            chiron = Chiron(Path(folder))
            owner = chiron.memory.create_account()["token"]
            chiron.memory.put_financial_context(
                owner,
                {"prior_awards": []},
                confirmed=True,
                expected_version=0,
                profile_patch={"enrollment": "enrolled"},
            )
            keys = seed(chiron.public)

            def compare(use_records, instant=CLOCK):
                return chiron.scholarships(
                    owner,
                    clock=instant,
                    compare_ids=[keys["A"], keys["B"]],
                    use_qualification_records=use_records,
                )["portfolios"]

            record = {
                "kind": "scholarship",
                "name": "비공개 장학금",
                "details": {"term": "2026-1", "award_status": "selected", "amount": 85000},
            }
            with patch("chiron.career_memory.now", return_value="2026-12-01T08:00:00+00:00"):
                chiron.memory.put_qualification_record(
                    owner, "private-award", record, confirmed=True, expected_version=0
                )
            self.assertEqual(
                compare(True)["combinations"][0]["simultaneous_awards_if_selected"], "compatible"
            )
            record["details"]["award_status"] = "received"
            with patch("chiron.career_memory.now", return_value=CLOCK.isoformat()):
                chiron.memory.put_qualification_record(
                    owner, "private-award", record, confirmed=True, expected_version=1
                )
            before = compare(True, CLOCK.replace(hour=8, minute=59))
            self.assertFalse(before["existing_award_terms_need_review"])
            scoped = compare(True)
            self.assertTrue(scoped["existing_award_terms_need_review"])
            self.assertEqual(scoped["combinations"][0]["simultaneous_applications"], "compatible")
            self.assertEqual(
                scoped["combinations"][0]["simultaneous_awards_if_selected"], "needs_verification"
            )
            self.assertIsNone(scoped["combinations"][0]["stated_one_off_total_krw_if_all_awarded"])
            self.assertNotIn("비공개 장학금", str(scoped))
            self.assertNotIn("85000", str(scoped))
            self.assertEqual(
                compare(False)["combinations"][0]["stated_one_off_total_krw_if_all_awarded"], 300000
            )
            reader = Path(folder) / "reader"
            chiron.memory.grant_client(owner, "client", "read_only", reader)
            with self.assertRaises(ChironError):
                chiron.scholarships(
                    reader.read_text().strip(), clock=CLOCK, use_qualification_records=True
                )

    def test_history_summary_matches_only_official_term_and_category(self):
        from chiron.financial_portfolios import qualification_award_review

        receipt = {
            "kind": "scholarship",
            "status": "confirmed",
            "effective_status": "confirmed",
            "name": "개인 장학금",
            "details": {
                "category": "living",
                "award_status": "received",
                "amount": 9876,
                "term": "2026-2",
                "restrictions": ["내부 규약"],
            },
        }
        selected = receipt | {"details": receipt["details"] | {"award_status": "selected"}}
        check = {
            "kind": "prior_award_type",
            "value": "living",
            "path": "required",
            "term": "2026-2",
        }
        profile = {"qualification_records": [receipt, selected]}
        self.assertFalse(
            qualification_award_review(
                profile, {"checks": [check | {"term": "2026-1"}, check | {"value": "tuition"}]}
            )
        )
        review = qualification_award_review(profile, {"checks": [check]})
        self.assertEqual(
            review,
            [
                {
                    "condition_path": "required",
                    "term": "2026-2",
                    "scope": "prior_award_type",
                    "receipt_recorded": True,
                    "selection_recorded": True,
                    "receipt_amount_recorded": True,
                    "restrictions_to_review": True,
                    "record_conflict": False,
                }
            ],
        )


class QualificationSchemas(TestCase):
    def test_current_write_examples_and_live_observed_rows_follow_documented_schemas(self):
        import json

        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("선택 개발 도구 jsonschema가 필요합니다.")

        from chiron.qualifications import KINDS as RECORD_KINDS
        from tests.test_qualification_readiness import ReadinessTest

        base = Path(__file__).resolve().parents[1] / "docs" / "modules"
        write = json.loads((base / "qualification-record.schema.json").read_bytes())
        view = json.loads((base / "opportunity-readiness.schema.json").read_bytes())
        for schema in (write, view):
            Draft202012Validator.check_schema(schema)
        writer = Draft202012Validator(write)
        self.assertEqual(set(write["properties"]["kind"]["enum"]), set(RECORD_KINDS))
        training = {
            "key": "course",
            "kind": "training",
            "name": "합성 직무교육",
            "confirmed": True,
            "expected_version": 0,
        }
        writer.validate(training | {"details": {"provider": "합성기관", "hours": 8}})
        self.assertFalse(writer.is_valid(training | {"details": {"unknown_field": "임의"}}))
        self.assertFalse(writer.is_valid(training | {"confirmed": False}))
        self.assertFalse(writer.is_valid(training | {"kind": "scholarship", "status": "absent"}))
        writer.validate(
            training | {"kind": "scholarship", "status": "absent", "details": {"term": "2026-1"}}
        )
        sample = ReadinessTest()
        sample.setUp()
        self.addCleanup(sample.doCleanups)
        current = sample.assess(sample.opportunity())
        Draft202012Validator(view).validate(current)
