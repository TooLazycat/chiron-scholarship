import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from zipfile import ZipFile

from chiron.career_memory import CareerMemory, LinkedCareerAccount
from chiron.collectors import pdf_worker
from chiron.core import ChironError, digest
from chiron.infrastructure import KINDS, MIGRATIONS, Database, installed_schema_version
from chiron.master_portfolio import MasterPortfolio
from chiron.operations import backup, migrate_personal, restore_backup, verify_backup

from .support import F

SOURCE = (
    "## 합성 설비점검\n"
    "행동: 계측값을 검산했습니다.\n"
    "팀 성과: 표본 12건을 정리했습니다.\n"
    "활동 기간: 2023-01 ~ 2023-03\n"
    "역량: 계측\n"
    "추론 역량: 리더십\n"
)


class MasterPortfolioTests(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.memory = CareerMemory(self.root / "data")
        self.owner = self.memory.create_account()["token"]
        self.other = self.memory.create_account()["token"]
        self.portfolio = MasterPortfolio(self.memory)

    def load(self, name="자료.md", text=SOURCE, **options):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return self.portfolio.import_file(self.owner, path, kind="portfolio", **options)

    def confirm(self, source):
        facts = self.portfolio.inventory(self.owner)["facts"]
        for fact in facts:
            if fact["source_id"] == source["id"] and fact["origin"] == "extracted":
                self.portfolio.review_fact(
                    self.owner,
                    fact["id"],
                    status="user_confirmed",
                    expected_version=fact["version"],
                )

    def test_original_revision_locator_review_and_reimport(self):
        first = self.load()
        self.assertEqual(first["version"], 1)
        self.assertEqual(self.load()["id"], first["id"])
        self.assertEqual(first["sha256"], sha256(SOURCE.encode()).hexdigest())
        self.assertFalse(self.portfolio.inventory(self.owner)["experiences"])
        self.confirm(first)
        inv = self.portfolio.inventory(self.owner)
        action = next(f for f in inv["facts"] if f["field"] == "action")
        self.assertEqual(action["locator"], "text line 2")
        self.assertEqual(action["value"], "계측값을 검산했습니다.")
        self.assertEqual(action["quote"], "행동: 계측값을 검산했습니다.")
        self.assertEqual(
            self.portfolio.fact_history(self.owner, action["id"])["reviews"][0]["status"],
            "proposed",
        )
        self.assertEqual(inv["experiences"][0]["team_result"], "표본 12건을 정리했습니다.")
        self.assertNotIn("리더십", str(inv["experiences"]))
        inferred = next(f for f in inv["facts"] if f["origin"] == "inferred")
        with self.assertRaises(ChironError):
            self.portfolio.review_fact(
                self.owner, inferred["id"], status="user_confirmed", expected_version=1
            )
        self.portfolio.review_fact(self.owner, action["id"], status="revoked", expected_version=2)
        self.assertFalse(self.portfolio.inventory(self.owner)["experiences"])
        with self.assertRaises(ChironError):
            self.portfolio.review_fact(
                self.owner, action["id"], status="user_confirmed", expected_version=2
            )
        second = self.load(text=SOURCE.replace("12건", "17건"), expected_version=1)
        self.assertEqual(second["version"], 2)
        self.assertEqual(
            self.portfolio.source(self.owner, first["id"], 1, original=True), SOURCE.encode()
        )
        self.assertNotIn(action["id"], str(self.portfolio.inventory(self.owner)))
        with self.assertRaises(ChironError):
            self.portfolio.review_fact(
                self.owner, action["id"], status="user_confirmed", expected_version=3
            )
        with self.assertRaises(ChironError):
            self.load(text=SOURCE, expected_version=1)

    def test_conflict_quarantines_confirmed_fact_before_new_source_is_approved(self):
        first = self.load()
        self.confirm(first)
        second = self.load("활동.txt", SOURCE.replace("12건", "15건").replace("2023-03", "2023-04"))
        inv = self.portfolio.inventory(self.owner)
        self.assertEqual(set(inv["duplicates"][0]["source_ids"]), {first["id"], second["id"]})
        self.assertEqual({c["field"] for c in inv["conflicts"]}, {"team_result", "period"})
        self.assertNotIn("team_result", inv["experiences"][0])
        self.assertNotIn("period", inv["experiences"][0])
        for fact in inv["facts"]:
            if fact["source_id"] == second["id"] and fact["field"] in {"team_result", "period"}:
                self.portfolio.review_fact(
                    self.owner, fact["id"], status="revoked", expected_version=1
                )
        restored = self.portfolio.inventory(self.owner)
        self.assertFalse(restored["conflicts"])
        self.assertEqual(restored["experiences"][0]["team_result"], "표본 12건을 정리했습니다.")

    def test_different_titles_with_same_action_stay_separate_duplicate_candidates(self):
        first = self.load()
        second = self.load("다른.md", SOURCE.replace("합성 설비점검", "합성 계측 실습"))
        self.confirm(first)
        self.confirm(second)
        inventory = self.portfolio.inventory(self.owner)
        self.assertEqual(inventory["duplicates"][0]["basis"], "same_action")
        self.assertEqual(len(inventory["experiences"]), 2)
        self.assertFalse(inventory["conflicts"])

    def test_original_and_review_require_local_owner_and_are_account_scoped(self):
        source = self.load()
        fid = self.portfolio.inventory(self.owner)["facts"][0]["id"]
        self.assertFalse(self.portfolio.inventory(self.other)["facts"])
        with self.memory.db.transaction() as conn:
            owner_id = self.memory._actor(conn, self.owner)
        with self.assertRaises(ChironError):
            self.portfolio.inventory(LinkedCareerAccount(owner_id))
        with self.assertRaises(ChironError):
            self.portfolio.source(self.other, source["id"], original=True)
        with self.assertRaises(ChironError):
            self.portfolio.review_fact(self.other, fid, status="user_confirmed", expected_version=1)
        keyfile = self.root / "reader"
        self.memory.grant_client(self.owner, "tester", "read_write", keyfile)
        with self.assertRaises(ChironError):
            self.portfolio.inventory(keyfile.read_text().strip())
        self.memory.delete_account(self.owner)
        with self.memory.db.transaction() as connection:
            for table in ("portfolio_fact_reviews", "portfolio_facts", "portfolio_sources"):
                self.assertEqual(
                    connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0
                )

    def test_manual_proposal_requires_complete_located_statement_and_keeps_ownership(self):
        source = self.load(
            text="# 장비 실험\n팀이 시료 120개를 검토했습니다.\n제 역할은 기록이었습니다.\n"
        )
        for field, locator, quote in (
            ("action", "text line 2", "팀이 시료 120개를 검토했습니다."),
            ("action", "text line 2", "20개"),
            ("action", "text line 4", "없음"),
        ):
            with self.assertRaises(ValueError):
                self.portfolio.propose_fact(
                    self.owner,
                    source["id"],
                    1,
                    subject="실험",
                    field=field,
                    locator=locator,
                    quote=quote,
                )
        proposed = self.portfolio.propose_fact(
            self.owner,
            source["id"],
            1,
            subject="실험",
            field="role",
            locator="text line 3",
            quote="제 역할은 기록이었습니다.",
        )
        self.assertEqual(proposed["status"], "proposed")
        self.assertEqual(proposed["value"], "제 역할은 기록이었습니다.")

    def test_credentials_link_docx_and_extraction_limit_are_explicit(self):
        self.load(text="자격증: 합성 자격증\n자격증: 다음 시험 준비 중\n")
        facts = self.portfolio.inventory(self.owner)["facts"]
        self.assertEqual(
            [f["value"] for f in facts if f["field"] == "certifications"], ["합성 자격증"]
        )
        linked = self.portfolio.import_link(self.owner, "https://example.org/activity")
        self.assertEqual(linked["format"], "url")
        with self.assertRaises(ValueError):
            self.portfolio.import_link(self.owner, "https://synthetic-user@example.org/activity")
        path = self.root / "활동.docx"
        with ZipFile(path, "w") as archive:
            archive.writestr(
                "word/document.xml",
                "<document><body><p><r><t>역할: 합성 측정 담당</t></r></p></body></document>",
            )
        docx = self.portfolio.import_file(self.owner, path, kind="project_report")
        self.assertEqual(docx["lines"][0]["locator"], "word/document.xml p1")
        large = self.load("대용량.txt", "a" * 2_000_001)
        self.assertEqual(large["extraction_issue"], "ATTACHMENT_LIMIT")
        self.assertFalse(large["lines"])

    def test_personal_contact_is_confirmed_separately_and_conflicts_across_sources(self):
        first = self.load(
            "resume.txt", "성명: 합성 이름\n이메일: demo@example.org\n전화번호: 000-000-0000\n"
        )
        self.confirm(first)
        self.load("other.txt", "이메일: other@example.org\n연락처: 확인 필요\n")
        inventory = self.portfolio.inventory(self.owner)
        self.assertEqual({f["field"] for f in inventory["facts"] if f["usable"]}, {"name", "phone"})
        self.assertEqual(inventory["conflicts"][0]["subject"], "applicant")
        self.assertEqual(inventory["conflicts"][0]["field"], "email")
        self.assertFalse(inventory["experiences"])

    def test_v033_explicit_upgrade_and_private_backup_preserve_owner_client_originals(self):
        data = self.root / "from-v033"
        Database(data, "public")
        db = data / "private.sqlite3"
        token, grant = "A" * 43, "B" * 43
        db.touch(mode=0o600)
        with closing(sqlite3.connect(db)) as con, con:
            for n in (1, 2, 3):
                con.executescript((MIGRATIONS / f"private_{n:03d}.sql").read_text())
            con.execute(f"PRAGMA application_id={KINDS['private']}")
            con.execute("PRAGMA user_version=3")
            con.execute("INSERT INTO accounts VALUES ('prior',?)", (digest(token),))
            con.execute("INSERT INTO profiles VALUES ('prior',1,?)", ('{"year":3}',))
            con.execute(
                "INSERT INTO local_client_grants VALUES ('prior','original','read_only',?)",
                (digest(grant),),
            )
        previous = db.read_bytes()
        with self.assertRaisesRegex(ChironError, "local-migrate"):
            CareerMemory(data)
        self.assertEqual(db.read_bytes(), previous)
        before = self.root / "before"
        report = migrate_personal(data, before)
        self.assertTrue(verify_backup(before)["includes_personal"])
        self.assertEqual(report["private_schema_version"], installed_schema_version("private"))
        with closing(sqlite3.connect(before / "private.sqlite3")) as con:
            self.assertEqual(con.execute("PRAGMA user_version").fetchone()[0], 3)
            self.assertEqual(con.execute("SELECT id FROM accounts").fetchone()[0], "prior")
        upgraded = CareerMemory(data)
        self.assertEqual(upgraded.local_access(token), "owner")
        self.assertEqual(upgraded.read(grant)["profile"]["year"], 3)
        self.assertEqual(upgraded.local_access(grant), "read_only")
        port = MasterPortfolio(upgraded)
        with self.assertRaises(ChironError):
            port.inventory(grant)
        path = self.root / "example.md"
        path.write_text(SOURCE, encoding="utf-8")
        source = port.import_file(token, path, kind="portfolio")
        fact = port.inventory(token)["facts"][0]
        port.review_fact(token, fact["id"], expected_version=1, status="user_confirmed")
        after, restored = self.root / "after", self.root / "restored"
        backup(data, after, include_personal=True)
        restore_backup(after, restored)
        transferred = MasterPortfolio(CareerMemory(restored))
        self.assertEqual(
            transferred.source(token, source["id"], 1, original=True), path.read_bytes()
        )
        self.assertEqual(
            transferred.fact_history(token, fact["id"]), port.fact_history(token, fact["id"])
        )
        self.assertEqual(transferred.inventory(token), port.inventory(token))
        if os.name != "nt":
            self.assertEqual((restored / "private.sqlite3").stat().st_mode & 0o077, 0)
        with self.assertRaises(ChironError):
            transferred.inventory(grant)

    def test_format_mismatch_and_large_original_fail_without_partial_registration(self):
        invalid = self.root / "wrong.pdf"
        invalid.write_bytes(b"ordinary synthetic text")
        with self.assertRaises(ChironError):
            self.portfolio.import_file(self.owner, invalid, kind="project_report")
        too_large = self.root / "large.txt"
        with too_large.open("wb") as fp:
            fp.truncate(32 * 1024 * 1024 + 1)
        with self.assertRaises(ChironError):
            self.portfolio.import_file(self.owner, too_large, kind="portfolio")
        self.assertFalse(self.portfolio.inventory(self.owner)["sources"])

    def test_pdf_page_locations_when_backend_is_installed(self):
        import sys

        if sys.platform != "darwin" and pdf_worker.installed_version() != pdf_worker.PDF_VERSION:
            self.skipTest("PDF extraction backend unavailable")
        pdf = self.portfolio.import_file(
            self.owner, F / "portable-korean-notice.pdf", kind="portfolio"
        )
        self.assertIsNone(pdf["extraction_issue"])
        self.assertTrue(all(line["locator"].startswith("PDF p") for line in pdf["lines"]))

    def test_existing_career_memory_experience_keeps_source_revision_and_competing_numbers(self):
        exp = self.memory.put_experience(
            self.owner,
            {
                "title": "합성 설비점검",
                "action": "측정했습니다.",
                "team_result": "표본 18건을 정리했습니다.",
                "status": "user_confirmed",
            },
        )
        original = self.portfolio.inventory(self.owner)
        self.assertEqual(original["experiences"][0]["version"], exp["version"])
        self.assertIn(f"{exp['id']}@1:team_result", original["experiences"][0]["fact_ids"])
        self.load()
        updated = self.portfolio.inventory(self.owner)
        self.assertEqual(updated["conflicts"][0]["field"], "team_result")
        self.assertNotIn("team_result", updated["experiences"][0])
