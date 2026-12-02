import json
import os
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from chiron import infrastructure, skill_monitor
from chiron.core import ChironError, Health, Scan
from chiron.skill_registry import inspect_skill, read_registry, review_skill

from .support import BASE_TIME, LATER, WorkspaceTest, source
from .test_skill_v02 import CATALOG


class MonitorTests(WorkspaceTest):
    def failure(
        self, code, *, mode="fixture", observed=BASE_TIME, stages=None, status=Health.PARTIAL
    ):
        return Scan(source(), status, observed, failure_code=code, mode=mode, stages=stages)

    def monitor(self, registry=CATALOG, **kwargs):
        return skill_monitor.monitor_skills(
            registry, self.store.db, **({"mode": "fixture"} | kwargs)
        )

    def history(self):
        return inspect_skill(CATALOG, "pypdf", db=self.store.db)["recent_monitor_runs"]

    def test_backfill_v8_stage_deduplication_budgets_cached_receipt_and_policy_stop(self):
        old_dir = self.location / "old"
        files = infrastructure._migration_files("public")[:8]
        with patch.object(infrastructure, "_migration_files", return_value=files):
            self.store.db = infrastructure.Database(old_dir, "public")
        nested = {"code": "ATTACHMENT_FAILED", "stage": "attachment", "resource": "a" * 24}
        stages = {"mode": "fixture", "failures": [nested, nested]}
        first = self.failure("ATTACHMENT_FAILED", stages=stages)
        self.store.apply([first, first, self.failure("ROBOTS_UNVERIFIED", stages=stages)])
        self.store.db = infrastructure.Database(old_dir, "public")
        self.store.apply([self.failure("ATTACHMENT_FAILED", observed=LATER)])
        self.assertEqual(self.monitor(mode="live")["signals"], [])
        run = {"results": [{"name": "pypdf", "status": "NO_MEASURED_GAIN"}]}
        with patch.object(skill_monitor, "evaluate_candidates", return_value=run) as probe:
            one = self.monitor(max_scans=1)
            self.assertTrue(one["more_scans"])
            two = self.monitor()
            three = self.monitor()
            self.assertEqual(probe.call_count, 1)
        by_code = {s["code"]: s for s in two["signals"]}
        self.assertEqual(by_code["ATTACHMENT_FAILED"]["observations"], 2)
        self.assertEqual(by_code["ROBOTS_UNVERIFIED"]["candidates"], [])
        self.assertEqual(three["runs"][0]["state"], "CACHED")
        self.assertEqual(three["runs"][0]["next_action"], "KEEP_BASELINE")
        (entry,) = self.history()
        self.assertEqual(entry["result"], run["results"][0])
        self.assertEqual(entry["revision_key"], three["runs"][0]["revision_key"])
        self.assertEqual(inspect_skill(CATALOG, "pypdf", db=self.store.db)["recent_reviews"], [])

    def reopen_review(self, name="pypdf"):
        for expected, target in (("REVIEWED", "REJECTED"), ("REJECTED", "REVIEWED")):
            review_skill(
                CATALOG,
                name,
                db=self.store.db,
                expected=expected,
                target=target,
                reason="synthetic review cycle",
                evidence="tests/test_skill_monitor.py",
            )

    def test_completed_probe_is_reused_only_in_its_own_review_cycle(self):
        self.store.apply([self.failure("ATTACHMENT_FAILED")])
        outcome = {"results": [{"status": "NO_MEASURED_GAIN"}]}
        with patch.object(skill_monitor, "evaluate_candidates", return_value=outcome):
            initial = self.monitor()["runs"][0]
            self.reopen_review("defusedxml")
            unrelated = self.monitor()["runs"][0]
            self.reopen_review()
            reopened = self.monitor()["runs"][0]
            repeat = self.monitor()["runs"][0]
        self.assertEqual(
            [r["state"] for r in (initial, unrelated, reopened, repeat)],
            ["FINISHED", "CACHED", "FINISHED", "CACHED"],
        )
        self.assertEqual(initial["run_id"], unrelated["run_id"])
        self.assertEqual(reopened["run_id"], repeat["run_id"])
        recent, original = self.history()
        self.assertNotEqual(recent["suite_key"], original["suite_key"])
        self.assertEqual(recent["revision_key"], original["revision_key"])
        self.assertEqual(recent["result"], original["result"])

    def test_reopening_review_during_evaluation_supersedes_the_old_claim(self):
        self.store.apply([self.failure("ATTACHMENT_FAILED")])
        outcome = {"results": [{"status": "IMPROVED_ON_SAMPLE"}]}

        def finish_after_new_review(_):
            self.reopen_review()
            return outcome

        with patch.object(
            skill_monitor, "evaluate_candidates", side_effect=finish_after_new_review
        ):
            in_flight = self.monitor()["runs"][0]
        with patch.object(skill_monitor, "evaluate_candidates", return_value=outcome):
            replacement = self.monitor()["runs"][0]
            repeat = self.monitor()["runs"][0]
        self.assertEqual(
            [r["state"] for r in (in_flight, replacement, repeat)],
            ["SUPERSEDED", "FINISHED", "CACHED"],
        )
        self.assertEqual(in_flight["next_action"], "REVIEW_REQUIRED")
        self.assertEqual(replacement["run_id"], repeat["run_id"])
        self.assertNotEqual(in_flight["run_id"], replacement["run_id"])
        self.assertEqual([r["state"] for r in self.history()], ["FINISHED", "SUPERSEDED"])

    def test_provenance_and_frozen_reads(self):
        wrong = {
            "mode": "live",
            "failures": [
                {"stage": "attachment", "code": "ATTACHMENT_FAILED", "resource": "0" * 24}
            ],
        }
        bad = {
            "mode": "fixture",
            "failures": [
                {"stage": "attachment", "code": "ATTACHMENT_FAILED", "resource": "private text"}
            ],
        }
        self.store.apply([self.failure("PRIVATE TEXT", stages=s) for s in (bad, wrong)])
        with self.store.db.transaction(write=True) as c:
            for index, report in enumerate(
                ("not json", json.dumps({"failure_code": "ATTACHMENT_FAILED", "status": "PARTIAL"}))
            ):
                c.execute(
                    "INSERT INTO scans VALUES (?,?,?,?)",
                    (f"{index:032x}", "campus", BASE_TIME, report),
                )
        with patch.dict(os.environ, CHIRON_FREEZE="1"), self.assertRaises(ChironError) as e:
            self.monitor()
        self.assertEqual(e.exception.code, "FROZEN")
        self.assertEqual(self.monitor()["signals"], [])
        for changes in ({"max_scans": 0}, {"max_evaluations": True}, {"mode": "all"}):
            with self.assertRaises(ValueError):
                self.monitor(**changes)
        with self.assertRaises(ValueError):
            skill_monitor.monitor_skills(CATALOG, infrastructure.Database(self.location, "private"))

    def test_incomplete_retry_prioritizes_untried_and_rechecks_when_environment_changes(self):
        self.store.apply([self.failure("ATTACHMENT_FAILED"), self.failure("FEED_PARSE_FAILED")])
        result = {"results": [{"status": "CANDIDATE_UNAVAILABLE"}]}
        with patch.object(skill_monitor, "evaluate_candidates", return_value=result) as probe:
            first = self.monitor(max_evaluations=1)
            second = self.monitor(max_evaluations=1, retry_incomplete=True)
            self.assertEqual([x["state"] for x in first["runs"]], ["FINISHED", "BUDGET_DEFERRED"])
            self.assertEqual([x["state"] for x in second["runs"]], ["CACHED", "FINISHED"])
            self.assertEqual(self.monitor()["evaluations_started"], 0)
            self.assertEqual(
                self.monitor(max_evaluations=1, retry_incomplete=True)["evaluations_started"], 1
            )
            with patch.object(skill_monitor, "probe_revision", return_value="b" * 64):
                self.assertEqual(self.monitor()["evaluations_started"], 2)
            self.assertEqual(probe.call_count, 5)

    def test_concurrent_claim_review_revocation_and_retry_after_interruption(self):
        self.store.apply([self.failure("ATTACHMENT_FAILED")])
        entered, resume = Event(), Event()

        def evaluate(report):
            entered.set()
            if not resume.wait(5):
                raise AssertionError("Timed out waiting for test worker")
            return {"results": [{"status": "IMPROVED_ON_SAMPLE"}]}

        with (
            patch.object(skill_monitor, "evaluate_candidates", side_effect=evaluate),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            first = pool.submit(self.monitor)
            try:
                self.assertTrue(entered.wait(5))
                self.assertEqual(self.monitor()["runs"][0]["state"], "IN_PROGRESS")
                review_skill(
                    CATALOG,
                    "pypdf",
                    db=self.store.db,
                    expected="REVIEWED",
                    target="REJECTED",
                    reason="withdrawn",
                    evidence="tests/test_skill_monitor.py",
                )
            finally:
                resume.set()
            self.assertEqual(first.result()["runs"][0]["state"], "SUPERSEDED")
        self.assertEqual(self.monitor()["runs"], [])
        review_skill(
            CATALOG,
            "pypdf",
            db=self.store.db,
            expected="REJECTED",
            target="REVIEWED",
            reason="rechecked",
            evidence="tests/test_skill_monitor.py",
        )
        with (
            patch.object(skill_monitor, "evaluate_candidates", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.monitor()
        with self.store.db.transaction(write=True) as c:
            c.execute("UPDATE skill_monitor_runs SET lease_until=0 WHERE state='RUNNING'")
        with patch.object(
            skill_monitor,
            "evaluate_candidates",
            return_value={"results": [{"status": "NO_MEASURED_GAIN"}]},
        ):
            self.assertEqual(self.monitor()["evaluations_started"], 1)
        self.assertEqual(
            [e["state"] for e in self.history()], ["FINISHED", "INTERRUPTED", "SUPERSEDED"]
        )

    def test_changed_catalog_cannot_self_review_and_old_result_stays_attached_to_revision(self):
        self.store.apply([self.failure("ATTACHMENT_FAILED")])
        self.monitor()
        registry = self.location / "catalog.json"
        rows = read_registry(CATALOG)
        row = next(r for r in rows if r["name"] == "pypdf")
        row["permissions"] = ["different local access"]
        registry.write_text(json.dumps(rows), encoding="utf-8")
        with patch.object(skill_monitor, "evaluate_candidates", side_effect=AssertionError):
            updated = self.monitor(registry)
        self.assertEqual(updated["evaluations_started"], 0)
        info = inspect_skill(registry, "pypdf", db=self.store.db)
        self.assertEqual(info["state"], "DISCOVERED")
        self.assertNotEqual(info["revision_key"], info["recent_monitor_runs"][0]["revision_key"])

    def test_worker_and_stored_probes_survive_public_backup(self):
        from chiron.cli import execute, parser
        from chiron.operations import backup, restore_backup

        capture = self.location / "capture.json"
        capture.write_text('{"pages":{}}', encoding="utf-8")
        self.store.apply([self.failure("FEED_PARSE_FAILED")])
        args = ["--data-dir", str(self.location), "worker", "--bundle", str(capture)]
        self.assertNotIn("skill_monitor", execute(parser().parse_args(args)))
        worker = execute(parser().parse_args([*args, "--evaluate-skills"]))
        self.assertEqual(worker["skill_monitor"]["evaluations_started"], 1)
        backup(self.location, self.location / "backup")
        restored = self.location / "restored"
        restore_backup(self.location / "backup", restored)
        with patch.dict(os.environ, CHIRON_FREEZE="1"):
            info = execute(
                parser().parse_args(["--data-dir", str(restored), "skill-inspect", "defusedxml"])
            )
        (receipt,) = info["recent_monitor_runs"]
        self.assertEqual(receipt["mode"], "fixture")
        self.assertEqual(receipt["revision_key"], info["revision_key"])
        self.assertFalse((restored / "private.sqlite3").exists())

    def test_public_feed_syntax_routes_from_collector_through_store_to_operator_cli(self):
        from chiron.cli import execute, parser
        from chiron.collectors.network import Page
        from chiron.collectors.runtime import run_collection

        from .support import HOME
        from .test_runtime_collection import RULE, MemoryFetch

        cases = [
            (
                "rss",
                Page(HOME, "<rss><channel><title>공지", "application/rss+xml"),
                "FEED_PARSE_FAILED",
            ),
            (
                "atom",
                Page(
                    HOME,
                    '<atom:feed xmlns:atom="http://www.w3.org/2005/Atom"><atom:title>',
                    "application/atom+xml",
                ),
                "FEED_PARSE_FAILED",
            ),
            ("rss", Page(HOME, "<html><body>gateway error", "text/html"), None),
            ("rss", Page(HOME, "<!DOCTYPE rss><rss/>", "application/rss+xml"), None),
            ("html", Page(HOME, "<![bogus]><html>", "text/html"), None),
            ("rss", ChironError("ROBOTS_UNVERIFIED", "policy stop"), None),
            ("atom", ChironError("DNS_ERROR", "network stop"), None),
        ]
        emitted = []
        for fmt, page, expected in cases:
            config = RULE if fmt == "html" else {"format": fmt}
            scan, report = run_collection(
                source(),
                config,
                MemoryFetch({HOME: page}),
                mode="fixture",
                max_pages=1,
                max_details=0,
                retries=0,
            )
            (diag,) = report["failures"]
            if expected:
                self.assertEqual((scan.failure_code, diag["cause"]), ("INVALID_RESPONSE", expected))
            else:
                self.assertNotEqual(diag.get("cause"), "FEED_PARSE_FAILED")
            emitted.append(scan)
        self.store.apply(emitted[:2])
        args = ["--data-dir", str(self.location), "skill-monitor", "--mode", "fixture"]
        actual = execute(parser().parse_args(args))
        (signal,) = actual["signals"]
        self.assertEqual((signal["code"], signal["observations"]), ("FEED_PARSE_FAILED", 2))
        (run,) = actual["runs"]
        self.assertEqual(run["name"], "defusedxml")
        self.assertEqual(actual["evaluations_started"], 1)
        self.store.apply(emitted[2:])
        replay = execute(parser().parse_args(args))
        self.assertEqual(replay["evaluations_started"], 0)
        self.assertEqual(
            next(s for s in replay["signals"] if s["code"] == "FEED_PARSE_FAILED")["observations"],
            2,
        )

    def test_linked_ole_hwp_routes_to_manual_review_only(self):
        from chiron.collectors.attachments import parse_attachment
        from chiron.collectors.network import Document
        from chiron.collectors.runtime import run_collection

        from .support import HOME, HOST
        from .test_runtime_collection import JSON_RULE, R1, A, MemoryFetch, api, detail

        ole = bytes.fromhex("d0cf11e0a1b11ae1") + bytes(504)
        attached = f"https://{HOST}/forms/notice.hwp"
        fetch = MemoryFetch(
            {
                HOME: api(HOME, [(R1, A)], next=None, total=1),
                R1: detail(
                    R1,
                    A,
                    '공고 세부내용을 확인하세요. <a href="/forms/notice.hwp">모집요강.hwp</a>',
                ),
                attached: Document(attached, ole, "application/octet-stream"),
            }
        )
        scan, report = run_collection(
            source(), JSON_RULE, fetch, mode="fixture", max_attachments=1, retries=0
        )
        self.assertEqual(scan.failure_code, "ATTACHMENT_UNSUPPORTED")
        self.assertEqual(report["failures"][0]["cause"], "HWP_UNSUPPORTED")
        self.store.apply([scan])
        result = self.monitor()
        (signal,) = result["signals"]
        self.assertEqual(signal["code"], "HWP_UNSUPPORTED")
        self.assertEqual([c["name"] for c in signal["candidates"]], ["pyhwp"])
        self.assertEqual(result["evaluations_started"], 0)
        for data, filename in [(b"other bytes", "notice.hwp"), (ole, "notice.bin")]:
            with self.assertRaises(ChironError) as e:
                parse_attachment(data, filename=filename, content_type="application/x-hwp")
            self.assertEqual(e.exception.code, "ATTACHMENT_UNSUPPORTED")
            self.assertIsNone(e.exception.diagnostic_cause)
        generic = dict(report["failures"][0])
        generic.pop("cause")
        stages = dict(scan.stages, failures=[*report["failures"], generic])
        self.assertEqual(
            skill_monitor._codes(dict(scan.coverage(), stages=stages), "fixture"),
            {"HWP_UNSUPPORTED", "ATTACHMENT_UNSUPPORTED"},
        )
