import json
from dataclasses import replace
from unittest.mock import patch

from chiron.cli import execute, parser
from chiron.collectors.discovery import auto_develop
from chiron.core import ChironError, Source
from chiron.engine_demo import HOME, LISTING, TITLES, _bundle

from .support import WorkspaceTest


class OnboardCandidateTests(WorkspaceTest):
    def setUp(self):
        super().setUp()
        csv = self.location / "school.csv"
        csv.write_text(
            f"학교명,홈페이지주소,본분교구분명,학교구분명,시도명\n합성대학교,{HOME},본교,대학교,서울\n",
            encoding="utf-8",
        )
        self.call("university-import", str(csv))
        self.pages = _bundle().pages
        self.bad = HOME + "jobs"
        self.pages[HOME] += f'<a href="{self.bad}">취업 장학 공지사항</a>'
        self.pages[self.bad] = "<article>신규 서비스 안내</article>"
        self.bundle = self.location / "fixture.json"
        self.bundle.write_text(json.dumps({"pages": self.pages}), encoding="utf-8")
        self.org = Source(
            "organization-1", "공공기관", "external", HOME, "directory", official=True
        )

    def call(self, *args):
        return execute(parser().parse_args(["--data-dir", str(self.location), *args]))

    def onboard(self, *args):
        return self.call("university-onboard", "합성대학교", "--bundle", str(self.bundle), *args)

    def registered(self, *args):
        return self.call("source-onboard", self.org.id, "--bundle", str(self.bundle), *args)

    def test_no_failing_candidates_persist_and_selected_rule_collects(self):
        stopped = self.onboard("--max-candidates", "1")
        self.assertFalse(stopped["validated"])
        self.assertEqual(stopped["unattempted_candidates"], 1)
        self.assertEqual(self.store.coverage()["registered_sources"], 0)
        passed = self.onboard()
        self.assertEqual([i["url"] for i in passed["candidate_attempts"]], [self.bad, LISTING])
        self.assertEqual(passed["candidate_attempts"][0]["failure_code"], "HOLDOUT_REQUIRED")
        self.assertTrue(passed["validated"])
        board = passed["source"]["id"]
        self.assertFalse(passed["active"])
        self.assertEqual(self.store.coverage()["registered_sources"], 1)
        with self.assertRaises(ChironError) as inactive:
            self.store.rule(board)
        self.assertEqual(inactive.exception.code, "NOT_FOUND")
        self.assertTrue(self.onboard("--activate")["active"])
        count = len(self.store.rule_history(board)["events"])
        self.assertTrue(self.onboard("--activate")["active"])
        self.assertEqual(len(self.store.rule_history(board)["events"]), count)
        result = self.call(
            "board-collect", board, "--bundle", str(self.bundle), "--pages", "2", "--details", "4"
        )
        self.assertEqual(result["diagnostics"]["details_parsed"], 4)
        item = self.call("search", "--keyword", TITLES[0])["items"][0]
        self.assertEqual(item["modes"], ["fixture"])

    def test_registered_institution_keeps_its_kind_and_bounds(self):
        self.store.register([self.org])
        result = self.registered()
        self.assertTrue(result["validated"])
        self.assertEqual(result["source"]["kind"], "external")
        self.assertIsNone(result["source"]["institution_id"])
        self.assertEqual(self.store.source(self.org.id), self.org)
        self.store.register([replace(self.org, listing_url=HOME + "some-path")])
        with self.assertRaises(ChironError) as missing:
            self.registered()
        self.assertEqual(missing.exception.code, "HOMEPAGE_REQUIRED")
        self.assertTrue(self.registered("--homepage", HOME)["validated"])
        with self.assertRaises(ChironError) as unexpected_host:
            self.registered("--homepage", "https://outside.example.org/")
        self.assertEqual(unexpected_host.exception.code, "DESTINATION_DENIED")

    def test_seed_revoked_during_validation_aborts_commit(self):
        self.store.register([self.org])

        def revoke(*args, **kwargs):
            result = auto_develop(*args, **kwargs)
            self.store.register([replace(self.org, enabled=False)])
            return result

        with patch("chiron.collection_admin.auto_develop", side_effect=revoke):
            stopped = self.registered("--activate", "--board-url", LISTING)
        self.assertEqual(stopped["failure_code"], "VERSION_CONFLICT")
        self.assertEqual(self.store.coverage()["registered_sources"], 1)
        with self.assertRaises(ChironError) as disabled:
            self.registered()
        self.assertEqual(disabled.exception.code, "SOURCE_DISABLED")

    def test_auto_activation_preserves_an_existing_real_rule_and_disabled_board(self):
        reviewed = self.onboard("--board-url", LISTING, "--activate", "--from-live-capture")
        board = self.store.source(reviewed["source"]["id"])
        active = self.store.rule(board.id)["version"]
        result = self.onboard("--activate")
        self.assertEqual(result["failure_code"], "VERSION_CONFLICT")
        self.assertEqual(self.store.rule(board.id)["version"], active)
        self.store.register([replace(board, enabled=False)])
        result = self.onboard("--activate")
        self.assertEqual(result["failure_code"], "RULE_SCOPE_CHANGED")
        self.assertFalse(self.store.source(board.id).enabled)

    def test_absent_homepage_capture_reports_discovery_failure(self):
        self.bundle.write_text(json.dumps({"pages": {}}), encoding="utf-8")
        result = self.onboard()
        self.assertEqual(result["failure_code"], "MISSING_SNAPSHOT")
        self.assertEqual(result["candidate_attempts"], [])
        self.assertEqual(result["discovery"]["status"], "UNVERIFIED")

    def test_access_failure_stops_sibling_probes(self):
        with patch(
            "chiron.collection_admin.auto_develop",
            side_effect=ChironError("RATE_LIMITED", "publisher limit"),
        ) as develop:
            result = self.onboard()
        self.assertEqual(develop.call_count, 1)
        self.assertEqual(result["failure_code"], "RATE_LIMITED")
        self.assertEqual(result["unattempted_candidates"], 1)
        self.assertEqual(self.store.coverage()["registered_sources"], 0)

    def test_operator_holdout_requires_pinned_board(self):
        with self.assertRaisesRegex(ValueError, "--board-url"):
            self.onboard("--holdout-url", LISTING + "?page=2")
        pinned = self.onboard("--board-url", LISTING, "--activate")
        self.assertEqual(pinned["source"]["listing_url"], LISTING)
        self.assertTrue(pinned["active"])
