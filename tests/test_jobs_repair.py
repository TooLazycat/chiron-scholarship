import os
from dataclasses import replace
from unittest.mock import patch

from chiron.collection_jobs import LEASE_SECONDS, CollectionJobs
from chiron.collectors.discovery import auto_develop
from chiron.core import ChironError
from chiron.engine_demo import HOLDOUT, LISTING, _bundle

from .support import WorkspaceTest, source


class RepairJobTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        self.at = 1_800_000_000
        self.queue = CollectionJobs(self.store, clock=lambda: self.at)
        self.source = replace(source(), listing_url=LISTING)
        result = auto_develop(self.store, self.source, _bundle(), mode="fixture")
        self.original = next(row["version"] for row in result["attempts"] if row["passed"])
        self.store.activate_rule(self.source.id, self.original)

    def policy(self, name):
        return self.queue.schedule(
            self.source.id, mode="fixture", max_pages=2, max_details=2, repair_policy=name
        )

    def work(self, capture=None):
        return self.queue.run_one(
            mode="fixture", fetcher_factory=lambda _: capture or _bundle(changed=True)
        )

    def test_manual_default_suspends(self):
        self.queue.schedule(self.source.id, mode="fixture")
        failed = self.work()
        self.assertEqual(failed["state"], "failed")
        self.assertEqual(self.queue.status()["repairs"], [])
        self.assertEqual(self.store.rule(self.source.id)["version"], self.original)

    def test_proposal_persists_holdout_without_activation(self):
        self.policy("propose")
        repair = self.work()["repair"]
        self.assertEqual((repair["state"], repair["policy"]), ("proposed", "propose"))
        self.assertEqual(repair["report"]["additional_pages"], 2)
        winner = next(a for a in repair["report"]["attempts"] if a["passed"])
        self.assertEqual(
            (winner["precision_hits"], winner["expected"], winner["novel_holdout_rows"]), (2, 2, 2)
        )
        self.assertEqual(
            self.store.rule(self.source.id, repair["candidate_version"])["parent"], self.original
        )
        self.assertEqual(self.store.rule(self.source.id)["version"], self.original)
        self.assertIsNone(self.work())

    def test_approved_repair_recollects_and_supports_rollback(self):
        self.policy("activate_validated")
        first = self.work()
        approved = first["repair"]
        self.assertEqual(
            (first["state"], approved["state"], approved["followup_state"]),
            ("failed", "activated", "pending"),
        )
        self.assertEqual(self.store.rule(self.source.id)["version"], approved["candidate_version"])
        attempt = self.queue.status()["attempts"][0]["stats"]
        self.assertEqual(
            (attempt["collection_requests"], attempt["repair_requests"], attempt["requests"]),
            (1, 2, 3),
        )
        self.assertIsNone(self.work())
        self.at += 2
        next_job = self.work()
        self.assertEqual(next_job["rule_version"], approved["candidate_version"])
        self.assertTrue(next_job["scan_id"])
        event = self.queue.status()["repairs"][0]
        self.assertEqual(
            (event["followup_state"], event["followup_scan_id"]),
            ("recollected", next_job["scan_id"]),
        )
        self.assertEqual(len(self.store.search()["items"]), 4)
        restored = self.store.rollback_rule(
            self.source.id, self.original, expected_active=approved["candidate_version"]
        )
        self.assertEqual(restored["version"], self.original)

    def test_no_semantic_holdout_stays_paused_and_repeat_budget_survives(self):
        self.policy("activate_validated")
        capture = _bundle(True)
        capture.pages[HOLDOUT] = capture.pages[HOLDOUT].replace("<th>제목</th>", "<th>비고</th>")
        bad = self.work(capture)
        self.assertEqual(bad["repair"]["state"], "failed")
        self.assertEqual(bad["repair"]["diagnostic"], "HOLDOUT_REQUIRED")
        self.assertEqual(bad["repair"]["report"]["cause"], "HOLDOUT_TITLE_COLUMN_UNCONFIRMED")
        self.assertEqual(bad["repair"]["candidate_version"], None)
        self.at += 60
        self.assertIsNone(self.work())
        self.policy("activate_validated")
        self.work()
        self.assertEqual(len(self.queue.status()["repairs"]), 1)
        self.assertEqual(self.store.rule(self.source.id)["version"], self.original)

    def test_missing_next_page_identifies_training_page_failure(self):
        self.policy("propose")
        capture = _bundle(changed=True)
        capture.pages[LISTING] = capture.pages[LISTING].split('<a rel="next"')[0] + "</main>"
        repair = self.work(capture)["repair"]
        self.assertEqual(repair["diagnostic"], "HOLDOUT_REQUIRED")
        self.assertEqual(repair["report"]["cause"], "NEXT_PAGE_UNCONFIRMED")
        self.assertEqual(repair["report"]["additional_pages"], 1)
        self.assertIsNone(repair["candidate_version"])

    def test_access_failure_skips_repair(self):
        self.policy("activate_validated")
        capture = _bundle(True)
        with patch.object(
            capture, "get", side_effect=ChironError("ROBOTS_DISALLOWED", "restricted")
        ) as read:
            job = self.work(capture)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(job["failure_code"], "ROBOTS_DISALLOWED")
        self.assertEqual(self.queue.status()["repairs"], [])

    def test_policy_revoked_during_repair_does_not_write_a_candidate(self):
        self.policy("activate_validated")
        capture = _bundle(True)
        get = capture.get

        def dispute(url):
            if url == HOLDOUT:
                self.policy("manual")
            return get(url)

        with patch.object(capture, "get", side_effect=dispute):
            result = self.work(capture)
        self.assertEqual(result["state"], "cancelled")
        self.assertEqual(result["repair"]["state"], "cancelled")
        self.assertEqual(self.store.rule(self.source.id)["version"], self.original)
        self.assertIsNone(result["repair"]["candidate_version"])

    def test_failed_first_recollection_cannot_start_another_repair_chain(self):
        self.policy("activate_validated")
        activated = self.work()["repair"]
        self.at += 2
        self.work(_bundle())
        rows = self.queue.status()["repairs"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["followup_state"], "failed")
        self.assertIsNotNone(rows[0]["followup_scan_id"])
        self.assertEqual(self.store.rule(self.source.id)["version"], self.original)
        self.assertEqual(rows[0]["report"]["followup"]["restored_version"], self.original)
        self.assertEqual(rows[0]["report"]["next_action"], "review_restored_rule")
        self.assertEqual(
            self.store.rule(self.source.id, activated["candidate_version"])["lifecycle_state"],
            "ROLLED_BACK",
        )
        self.at += 1000
        self.assertIsNone(self.work())

    def test_followup_transport_failure_does_not_rollback(self):
        self.policy("activate_validated")
        candidate = self.work()["repair"]["candidate_version"]
        self.at += 2
        capture = _bundle(True)
        with patch.object(
            capture, "get", side_effect=ChironError("ROBOTS_DISALLOWED", "restricted")
        ):
            self.work(capture)
        event = self.queue.status()["repairs"][0]
        self.assertEqual(event["report"]["followup"]["code"], "ROBOTS_DISALLOWED")
        self.assertNotIn("restored_version", event["report"]["followup"])
        self.assertEqual(self.store.rule(self.source.id)["version"], candidate)

    def test_followup_does_not_rollback_after_operator_reactivation(self):
        self.policy("activate_validated")
        candidate = self.work()["repair"]["candidate_version"]
        self.store.activate_rule(self.source.id, self.original)
        self.store.activate_rule(self.source.id, candidate)
        self.at += 2
        self.work(_bundle())
        self.assertEqual(
            self.queue.status()["repairs"][0]["report"]["next_action"], "operator_review"
        )
        self.assertEqual(self.store.rule(self.source.id)["version"], candidate)

    def test_followup_does_not_rollback_after_policy_revocation(self):
        self.policy("activate_validated")
        candidate = self.work()["repair"]["candidate_version"]
        self.policy("manual")
        self.at += 2
        self.work(_bundle())
        self.assertEqual(self.store.rule(self.source.id)["version"], candidate)

    def test_aba_active_pointer_change_during_holdout_is_fenced(self):
        self.policy("activate_validated")
        original = self.store.rule(self.source.id)
        self.store.save_rule(self.source, "alternate", original["config"], original["report"])
        capture = _bundle(True)
        get = capture.get

        def switch(url):
            if url == HOLDOUT:
                self.store.activate_rule(self.source.id, "alternate")
                self.store.activate_rule(self.source.id, self.original)
            return get(url)

        with patch.object(capture, "get", side_effect=switch):
            result = self.work(capture)
        self.assertEqual(result["repair"]["state"], "cancelled")
        self.assertEqual(result["repair"]["diagnostic"], "VERSION_CONFLICT")
        self.assertEqual(self.store.rule(self.source.id)["version"], self.original)

    def test_freeze_mid_holdout_prevents_rule_writes(self):
        self.policy("activate_validated")
        capture = _bundle(True)
        get = capture.get

        def freeze(url):
            if url == HOLDOUT:
                os.environ["CHIRON_FREEZE"] = "1"
            return get(url)

        with patch.dict(os.environ), patch.object(capture, "get", side_effect=freeze):
            with self.assertRaisesRegex(ChironError, "freeze"):
                self.work(capture)
            self.assertEqual(self.store.rule(self.source.id)["version"], self.original)
            self.assertEqual(self.queue.status()["repairs"][0]["state"], "running")
        self.at += LEASE_SECONDS
        self.assertIsNone(self.work())
        self.assertEqual(self.queue.status()["repairs"][0]["state"], "interrupted")

    def test_fixture_cannot_replace_real_mode(self):
        observed = auto_develop(self.store, self.source, _bundle(), mode="live_snapshot")
        real = next(r["version"] for r in observed["attempts"] if r["passed"])
        self.store.activate_rule(self.source.id, real)
        self.policy("activate_validated")
        self.assertNotIn("repair", self.work())
        self.assertEqual(self.store.rule(self.source.id)["version"], real)
        self.assertFalse(self.queue.status()["repairs"])

    def test_crash_after_repair_reservation_preserves_single_attempt(self):
        self.policy("activate_validated")
        capture = _bundle(True)
        get = capture.get

        def crash(url):
            if url == HOLDOUT:
                raise SystemExit("simulated stop during holdout")
            return get(url)

        with patch.object(capture, "get", side_effect=crash), self.assertRaises(SystemExit):
            self.work(capture)
        self.assertEqual(self.queue.status()["repairs"][0]["state"], "running")
        self.at += LEASE_SECONDS
        self.assertIsNone(self.work())
        self.assertEqual(self.queue.status()["repairs"][0]["state"], "interrupted")
        self.at += 30
        self.work()
        repairs = self.queue.status()["repairs"]
        self.assertEqual(len(repairs), 1)
        self.assertEqual(repairs[0]["candidate_version"], None)
        self.assertEqual(self.store.rule(self.source.id)["version"], self.original)
