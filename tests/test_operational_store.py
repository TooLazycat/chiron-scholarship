import hashlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from chiron.core import ChironError, Health, Scan
from chiron.infrastructure import Database
from chiron.operations import backup, status_report
from chiron.service import Chiron
from chiron.skill_registry import discover_skills

from .support import BASE_TIME, LATER, WorkspaceTest, notice, scan, source


class OperationalStoreTests(WorkspaceTest):
    def test_operator_can_diagnose_scope_without_contacting_a_provider(self):
        path = Path(__file__).resolve().parents[1] / "configs/skill_registry.json"
        report = discover_skills(path, "INSUFFICIENT_SCOPE", github=True, provider=object())
        self.assertEqual(report["installed_count"], 0)
        self.assertIn("PyJWT", [item["name"] for item in report["candidates"]])
        self.assertFalse(report["remote"]["attempted"])
        self.assertEqual(report["remote"]["status"], "INTERNAL_ACTION")

    def test_failed_refresh_keeps_observation_clock_and_reports_unverified_status(self):
        record = notice(deadline="2026-12-10")
        self.store.apply([scan(record, mode="live_snapshot")])
        self.store.apply([Scan(source(), Health.BLOCKED, LATER, failure_code="ROBOTS_UNVERIFIED")])
        row = self.store.get(record.key, history=True)
        f = row["freshness"]
        self.assertFalse(f["checked_live_for_this_request"])
        self.assertFalse(f["current_recruitment_status_confirmed"])
        self.assertIn("eligibility", f["fields_requiring_review"])
        self.assertNotIn("deadline_at", f["fields_requiring_review"])
        self.assertEqual(
            f["latest_source_scans"]["campus"],
            {
                "checked_at": LATER,
                "mode": "live",
                "status": "BLOCKED",
                "failure_code": "ROBOTS_UNVERIFIED",
            },
        )
        self.assertEqual(row["last_observed_at"], BASE_TIME)
        self.assertEqual(row["evidence"]["deadline_at"]["observed_at"], BASE_TIME)
        self.assertEqual(len(row["versions"]), 1)
        self.assertEqual(self.store.search(limit=1)["items"][0]["freshness"], f)
        self.assertIsNone(status_report(self.location)["last_successful_live_scan"])

    def test_old_matching_internship_is_found_across_the_full_store(self):
        older = notice("old", title="전력 인턴십")
        self.store.apply([scan(older)])
        newest = [notice(str(i), title="일반 공지") for i in range(1000)]
        self.store.apply([scan(*newest, observed=LATER)])
        token = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(token, {"major": "전력"})
        self.assertNotIn(
            older.key, {v["id"] for v in self.store.search(limit=100, offset=900)["items"]}
        )
        result = self.chiron.recommendations(token)
        self.assertEqual(result["items"][0]["opportunity"]["id"], older.key)
        self.assertEqual(result["items"][0]["reasons"]["matched_terms"], ["전력"])
        self.assertEqual(
            (
                result["stored_opportunities"],
                result["opportunities_considered"],
                result["omitted_by_candidate_limit"],
            ),
            (1001, 1001, 0),
        )

    def test_status_and_public_backup_create_no_private_database(self):
        unseen = self.location / "unseen"
        self.assertFalse(status_report(unseen)["ready"])
        self.assertFalse(unseen.exists())
        self.store.apply([scan(notice(), mode="live_snapshot")])
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "공개 백업"
            result = backup(self.location, path)
            self.assertEqual(result, json.loads((path / "manifest.json").read_text()))
            self.assertEqual([row["filename"] for row in result["files"]], ["public.sqlite3"])
            self.assertEqual(status_report(path)["opportunities"], 1)
            self.assertFalse((self.location / "private.sqlite3").exists())
            body = (path / "manifest.json").read_bytes()
            with self.assertRaises(FileExistsError):
                backup(self.location, path)
            self.assertEqual((path / "manifest.json").read_bytes(), body)

    def test_opt_in_private_snapshot_restores_only_committed_data_and_excludes_credentials(self):
        token = self.chiron.memory.create_account()["token"]
        self.chiron.memory.put_profile(token, {"major": "전력"})
        (self.location / "local.token").write_text(token)
        with TemporaryDirectory() as tmp:
            dest = Path(tmp) / "한글 백업"
            with self.store.db.transaction(write=True) as pending:
                pending.execute("INSERT INTO sources VALUES('not-committed','{}')")
                result = backup(self.location, dest, include_personal=True)
                self.assertEqual(status_report(dest)["opportunities"], 0)
            self.assertEqual(result["consistency"], "per_database")
            self.assertEqual(
                {f.name for f in dest.iterdir()},
                {"manifest.json", "private.sqlite3", "public.sqlite3"},
            )
            self.assertEqual(Chiron(dest).memory.read(token)["profile"]["major"], "전력")
            self.assertNotIn(token.encode(), (dest / "private.sqlite3").read_bytes())
            for row in result["files"]:
                db = dest / row["filename"]
                self.assertEqual(row["sha256"], hashlib.sha256(db.read_bytes()).hexdigest())
                if os.name != "nt":
                    self.assertEqual(db.stat().st_mode & 0o777, 0o600)
            with Database(dest, "public", read_only=True).transaction() as conn:
                self.assertFalse(
                    conn.execute("SELECT 1 FROM sources WHERE id='not-committed'").fetchone()
                )

    def test_failed_backup_leaves_no_completed_destination_and_freeze_blocks_new_private_schema(
        self,
    ):
        dest = self.location / "attempt"
        with (
            patch("chiron.operations._snapshot", side_effect=OSError("disk full")),
            self.assertRaises(OSError),
        ):
            backup(self.location, dest)
        self.assertFalse(dest.exists())
        with patch.dict(os.environ, {"CHIRON_FREEZE": "1"}), self.assertRaises(ChironError):
            Database(self.location, "private")
        self.assertFalse((self.location / "private.sqlite3").exists())
