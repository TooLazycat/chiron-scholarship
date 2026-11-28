import json
import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from unittest.mock import patch

from chiron import infrastructure
from chiron.collection_jobs import LEASE_SECONDS, RECHECK_SECONDS, CollectionJobs
from chiron.collectors.network import Page
from chiron.core import ChironError
from chiron.infrastructure import KINDS, Database

from .support import HOME, WorkspaceTest, notice, scan, source


class FixtureSite:
    def __init__(self):
        self.titles = ["장학생 신청 공고", "인턴 모집 공고"]
        self.failure = None
        self.detail_failure = None
        self.calls = []

    def get(self, url):
        self.calls.append(url)
        if self.failure:
            raise ChironError(self.failure, "synthetic diagnostic")
        if url == HOME:
            rows = [
                {"url": f"{HOME}/{n}", "title": title} for n, title in enumerate(self.titles, 10)
            ]
            return Page(
                url,
                json.dumps({"total": len(rows), "items": rows, "next": None}),
                "application/json",
            )
        if self.detail_failure:
            raise ChironError(self.detail_failure, "synthetic detail diagnostic")
        title = self.titles[int(url.rpartition("/")[2]) - 10]
        return Page(
            url,
            f"<main><article><h1>{title}</h1><p>접수 마감: 2026년 12월 11일 오후 5시</p></article></main>",
        )


class JobTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.at = 1_800_000_000
        self.queue = CollectionJobs(self.store, clock=lambda: self.at)
        self.site = FixtureSite()
        self.source = source()
        self.config = {
            "format": "json",
            "items": "items",
            "title": "title",
            "url": "url",
            "next": "next",
            "total": "total",
        }
        self.activate("v1")
        self.queue.schedule(self.source.id, interval_seconds=60, max_details=1, mode="fixture")

    def activate(self, version):
        self.store.save_rule(self.source, version, self.config, {"passed": True, "mode": "fixture"})
        self.store.activate_rule(self.source.id, version)

    def work(self, queue=None):
        return (queue or self.queue).run_one(mode="fixture", fetcher_factory=lambda _: self.site)

    def test_incremental_rotation_change_and_periodic_recheck(self):
        first = self.work()
        self.assertEqual(first["state"], "partial")
        self.assertEqual(self.site.calls, [HOME, HOME + "/10"])
        self.assertEqual(self.queue.status()["attempts"][0]["stats"]["incremental"]["new"], 2)
        self.assertIsNone(self.work())
        self.site.calls.clear()
        self.at += 60
        reopened = CollectionJobs(type(self.store)(self.location), clock=lambda: self.at)
        self.work(reopened)
        self.assertEqual(self.site.calls, [HOME, HOME + "/11"])
        self.site.calls.clear()
        self.at += 60
        self.work()
        self.assertEqual(self.site.calls, [HOME])
        self.site.titles[0] = "장학생 신청 변경 공고"
        self.site.calls.clear()
        self.at += 60
        self.work()
        self.assertEqual(self.site.calls, [HOME, HOME + "/10"])
        [details] = [
            row for row in self.store.search()["items"] if row["canonical_url"] == HOME + "/10"
        ]
        self.assertEqual(details["title"], "장학생 신청 변경 공고")
        self.assertEqual(len(self.store.get(details["id"], history=True)["versions"]), 2)
        self.site.calls.clear()
        self.at += RECHECK_SECONDS
        self.work()
        self.assertEqual(self.site.calls, [HOME, HOME + "/11"])

    def test_failure_retry_limit_and_no_false_empty(self):
        self.site.failure = "SERVER_ERROR"
        first = self.work()
        self.assertEqual(first["state"], "retry")
        self.assertIsNone(self.work())
        self.at += 30
        self.assertEqual(self.work()["attempt_count"], 2)
        self.at += 60
        last = self.work()
        self.assertEqual(
            (last["id"], last["attempt_count"], last["state"]), (first["id"], 3, "failed")
        )
        self.assertEqual(self.site.calls, [HOME] * 3)
        self.assertEqual(
            self.queue.status(failed_only=True)["jobs"][0]["failure_code"], "SERVER_ERROR"
        )
        self.assertNotIn("EMPTY_VERIFIED", self.store.coverage()["statuses"])
        self.assertEqual(len(self.queue.status()["attempts"]), 3)

    def test_access_restriction_pauses_and_preserves_prior_observations(self):
        self.work()
        self.at += 60
        self.site.failure = "ROBOTS_DISALLOWED"
        result = self.work()
        self.assertEqual(result["state"], "failed")
        self.assertEqual(
            self.queue.status(self.source.id)["schedules"][0]["suspended_reason"],
            "ROBOTS_DISALLOWED",
        )
        self.at += 60 * 60
        self.assertIsNone(self.work())
        self.assertEqual(len(self.store.search()["items"]), 2)
        self.queue.schedule(self.source.id, interval_seconds=60, max_details=1, mode="fixture")
        self.site.failure = None
        self.assertIsNotNone(self.work())

    def test_degraded_and_fixture_rules_cannot_run_live(self):
        called = []
        self.queue.schedule(self.source.id, interval_seconds=60, max_details=1, mode="live")
        live = self.queue.run_one(fetcher_factory=lambda _: called.append(True))
        self.assertEqual(live["failure_code"], "RULE_UNVALIDATED")
        self.assertFalse(called)
        self.queue.schedule(self.source.id, interval_seconds=60, max_details=1, mode="fixture")
        self.store.mark_rule(self.source.id, "v1", "DEGRADED")
        self.at += 2
        self.assertEqual(self.work()["failure_code"], "RULE_DEGRADED")
        self.assertFalse(self.site.calls)

    def test_replay_worker_cannot_consume_or_pause_live_schedule(self):
        self.queue.schedule(self.source.id, mode="live")
        before = self.queue.status()
        self.assertIsNone(self.work())
        self.assertEqual(self.queue.status(), before)
        self.assertFalse(self.site.calls)

    def test_mode_changed_after_worker_exit_can_reclaim_cancelled_lease(self):
        self.assertIsNotNone(self.queue._claim("fixture"))
        self.queue.schedule(self.source.id, mode="live")
        self.assertIsNone(self.queue.run_one())
        self.at += LEASE_SECONDS
        live = self.queue.run_one()
        self.assertEqual(live["failure_code"], "RULE_UNVALIDATED")
        self.assertEqual(
            {job["state"] for job in self.queue.status()["jobs"]}, {"failed", "cancelled"}
        )

    def test_live_queue_and_offline_lease_are_independent(self):
        other = source("another-source")
        self.store.register([other])
        self.queue.schedule(other.id, mode="live")
        held = self.queue._claim("fixture")
        production = self.queue._claim("live")
        self.assertEqual(held["source_id"], self.source.id)
        self.assertEqual(production["source_id"], other.id)
        self.assertEqual(self.queue.status(limit=1)["totals"], {"schedules": 2, "jobs": 2})
        self.assertTrue(self.queue.status(limit=1)["truncated"])

    def test_adapter_exception_isolated_and_raw_error_message_excluded(self):
        with patch.object(
            self.site, "get", side_effect=RuntimeError("DO_NOT_LOG: private credential")
        ):
            result = self.work()
        self.assertEqual(result["failure_code"], "COLLECTOR_ERROR")
        self.assertNotIn("DO_NOT_LOG", json.dumps(self.queue.status()))
        self.assertNotIn("DO_NOT_LOG", json.dumps(self.store.coverage()))
        self.at += 60
        self.assertEqual(self.work()["state"], "partial")

    def test_new_active_rule_invalidates_detail_checkpoints(self):
        self.work()
        self.site.calls.clear()
        self.activate("v2")
        self.at += 60
        self.work()
        self.assertEqual(self.site.calls, [HOME, HOME + "/10"])
        self.assertEqual(self.queue.status()["attempts"][0]["stats"]["incremental"]["changed"], 2)

    def test_same_source_pending_run_keeps_lease_during_cancellation(self):
        busy, resume = Event(), Event()
        real_get = self.site.get

        def blocking(url):
            busy.set()
            if not resume.wait(5):
                raise RuntimeError("test collector remained blocked")
            return real_get(url)

        with patch.object(self.site, "get", blocking), ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.work)
            try:
                self.assertTrue(busy.wait(5))
                self.assertIsNone(self.work())
                self.queue.schedule(self.source.id, enabled=False)
                self.assertIsNone(self.work())
            finally:
                resume.set()
            self.assertEqual(first.result()["state"], "cancelled")
        self.assertEqual(self.store.search()["items"], [])
        self.assertEqual(self.queue.status()["schedules"][0]["enabled"], 0)

    def test_true_process_exit_and_recovery(self):
        program = """
import os,sys
from pathlib import Path
from chiron.collection_jobs import CollectionJobs
from chiron.opportunities import OpportunityStore
class Exiting:
    def get(self,url):
        os._exit(31)
queue=CollectionJobs(OpportunityStore(Path(sys.argv[1])),clock=lambda: int(sys.argv[2]))
queue.run_one(mode='fixture',fetcher_factory=lambda source:Exiting())
"""
        env = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / "src"))
        crash = subprocess.run(
            [sys.executable, "-c", program, str(self.location), str(self.at)],
            env=env,
            capture_output=True,
            timeout=8,
        )
        self.assertEqual(crash.returncode, 31, crash.stderr)
        self.assertEqual(self.queue.status()["jobs"][0]["state"], "running")
        self.assertIsNone(self.work())
        self.at += LEASE_SECONDS
        self.assertIsNone(self.work())
        self.assertEqual(self.queue.status()["attempts"][0]["failure_code"], "LEASE_EXPIRED")
        self.at += 30
        recovered = self.work()
        self.assertEqual((recovered["attempt_count"], recovered["state"]), (2, "partial"))
        self.assertEqual(len(self.store.search()["items"]), 2)
        self.assertEqual(
            {a["outcome"] for a in self.queue.status()["attempts"]}, {"interrupted", "partial"}
        )

    def test_sqlite_write_collision_serializes_and_readers_still_open(self):
        entered = Event()

        def work_after_barrier():
            entered.set()
            return self.work()

        with closing(sqlite3.connect(self.store.db.path)) as holding:
            holding.execute("BEGIN IMMEDIATE")
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(work_after_barrier)
                try:
                    self.assertTrue(entered.wait(5))
                    self.assertFalse(result.done())
                    readonly_user = type(self.store)(self.location)
                    self.assertEqual(readonly_user.search()["items"], [])
                finally:
                    holding.rollback()
                self.assertEqual(result.result(timeout=10)["attempt_count"], 1)
        self.assertEqual(len(self.store.search()["items"]), 2)
        self.assertEqual(len(self.queue.status()["jobs"]), 1)

    def test_atomic_observations_and_attempt_completion(self):
        import chiron.collection_jobs as module

        with (
            patch.object(
                module._DetailSelection,
                "save",
                side_effect=sqlite3.OperationalError("synthetic integrity failure"),
            ),
            self.assertRaises(sqlite3.OperationalError),
        ):
            self.work()
        self.assertFalse(self.store.search()["items"])
        self.assertEqual(self.queue.status()["jobs"][0]["state"], "running")
        self.assertIsNone(self.queue.status()["jobs"][0]["scan_id"])
        self.at += LEASE_SECONDS
        self.work()
        self.at += 30
        self.assertEqual(self.work()["attempt_count"], 2)
        self.assertEqual(len(self.store.search()["items"]), 2)

    def test_priority_and_cooldown_between_sources_with_same_host(self):
        other = source("second-school")
        self.store.save_rule(other, "v1", self.config, {"passed": True, "mode": "fixture"})
        self.store.activate_rule(other.id, "v1")
        self.queue.schedule(other.id, priority=5, mode="fixture")
        self.assertEqual(self.work()["source_id"], other.id)
        self.assertIsNone(self.work())
        self.at += 2
        self.assertEqual(self.work()["source_id"], self.source.id)

    def test_schedule_idempotent_source_bounds_and_real_empty(self):
        self.site.titles.clear()
        success = self.work()
        self.assertEqual(success["state"], "succeeded")
        self.assertEqual(self.store.coverage()["statuses"], {"EMPTY_VERIFIED": 1})
        due = self.queue.status()["schedules"][0]["next_due_at"]
        again = self.queue.schedule(
            self.source.id, interval_seconds=60, max_details=1, mode="fixture"
        )
        self.assertEqual(again["next_due_at"], due)
        for invalid in (
            {"max_pages": 6},
            {"interval_seconds": False},
            {"max_details": 25},
            {"due_at": float("nan")},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.queue.schedule(self.source.id, **invalid)
        for invalid in ("wrong", "fixture", "live_snapshot"):
            with self.assertRaises(ValueError):
                self.queue.run_one(mode=invalid)

    def test_failed_detail_does_not_mark_as_verified_or_block_other_detail(self):
        self.site.detail_failure = "DETAIL_PARSE_FAILED"
        self.work()
        self.assertEqual(self.site.calls, [HOME, HOME + "/10"])
        self.at += 60
        self.site.detail_failure = None
        self.site.calls.clear()
        self.work()
        self.assertEqual(self.site.calls, [HOME, HOME + "/11"])
        self.at += 60
        self.site.calls.clear()
        self.work()
        self.assertEqual(self.site.calls, [HOME, HOME + "/10"])


class MigrationTests(WorkspaceTest):
    def v1(self, directory):
        directory.mkdir(mode=0o700)
        path = directory / "public.sqlite3"
        with closing(sqlite3.connect(path)) as c:
            c.executescript(
                (infrastructure.MIGRATIONS / "public_001.sql").read_text(encoding="utf-8")
            )
            c.execute(f"PRAGMA application_id={KINDS['public']}")
            c.execute("PRAGMA user_version=1")
            c.execute("INSERT INTO sources VALUES ('preserved','{}')")
            c.commit()
        return path

    def test_upgrade_v1_preserves_data_and_reopening_is_idempotent(self):
        directory = self.location / "migrate"
        self.v1(directory)
        for _ in range(2):
            db = Database(directory, "public")
            with db.transaction() as c:
                self.assertEqual(
                    c.execute("SELECT count(*) FROM sources WHERE id='preserved'").fetchone()[0], 1
                )
                self.assertGreaterEqual(c.execute("PRAGMA user_version").fetchone()[0], 2)
                self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                self.assertFalse(c.execute("PRAGMA foreign_key_check").fetchall())

    def test_failed_upgrade_rolls_back_ddl_version_and_preserves_data(self):
        directory = self.location / "rollback"
        path = self.v1(directory)
        scripts = self.location / "bad-migrations"
        scripts.mkdir()
        (scripts / "public_001.sql").write_text("SELECT 1;", encoding="utf-8")
        (scripts / "public_002.sql").write_text(
            "CREATE TABLE should_rollback(x); INVALID SQL;", encoding="utf-8"
        )
        with (
            patch.object(infrastructure, "MIGRATIONS", scripts),
            self.assertRaises(sqlite3.DatabaseError),
        ):
            Database(directory, "public")
        with closing(sqlite3.connect(path)) as c:
            self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertFalse(
                c.execute("SELECT 1 FROM sqlite_master WHERE name='should_rollback'").fetchall()
            )
            self.assertEqual(c.execute("SELECT id FROM sources").fetchone()[0], "preserved")
        Database(directory, "public")

    def test_freeze_precludes_creation_migration_and_indirect_writes(self):
        old = self.location / "legacy"
        path = self.v1(old)
        self.store.apply([scan(notice())])
        nonexistent = self.location / "untouched"
        with patch.dict(os.environ, CHIRON_FREEZE="1"):
            for directory in (nonexistent, old):
                with self.assertRaisesRegex(ChironError, "[Ff]reeze"):
                    Database(directory, "public")
            self.assertFalse(nonexistent.exists())
            frozen = type(self.store)(self.location)
            self.assertEqual(len(frozen.search()["items"]), 1)
            with self.assertRaises(ChironError):
                frozen.register([source("other")])
            with frozen.db.transaction() as c, self.assertRaises(sqlite3.OperationalError):
                c.execute("DELETE FROM scans")
            with self.assertRaises(ChironError):
                CollectionJobs(frozen).run_one()
            self.assertIn("token", self.chiron.memory.create_account())
            with closing(sqlite3.connect(path)) as c:
                self.assertEqual(c.execute("PRAGMA user_version").fetchone()[0], 1)
