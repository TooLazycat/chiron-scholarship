import unittest
from unittest.mock import patch

from scripts import integration_gate as gate


class IntegrationPolicyTests(unittest.TestCase):
    def test_current_reviewed_pr_is_bound_to_both_tips(self):
        pr = {
            "isCrossRepository": False,
            "headRefName": "work",
            "baseRefName": "main",
            "headRefOid": "candidate",
            "baseRefOid": "base",
            "isDraft": False,
            "reviewDecision": "APPROVED",
            "mergeStateStatus": "CLEAN",
        }
        gate.verify_pr(pr, "candidate", "base", "work")
        for key, value in (
            ("headRefOid", "other"),
            ("baseRefOid", "advanced"),
            ("isCrossRepository", True),
            ("baseRefName", "another"),
            ("reviewDecision", "CHANGES_REQUESTED"),
            ("reviewDecision", "REVIEW_REQUIRED"),
            ("isDraft", True),
            ("mergeStateStatus", "BLOCKED"),
        ):
            with self.subTest(key=key), self.assertRaises(ValueError):
                gate.verify_pr(pr | {key: value}, "candidate", "base", "work")

    def test_binary_db_and_private_file_paths_are_rejected_without_printing_contents(self):
        for path in ("data/personal.sqlite3-wal", "notes/private.db", ".env", "backup/.ssh/config"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                gate.review_path(path)
        gate.review_path("docs/modules/local-memory.schema.json")
        with (
            patch.object(gate, "git", side_effect=["abc history/record.bin", "blob"]),
            patch.object(gate.subprocess, "check_output", return_value=b"SQLite format 3\0payload"),
            self.assertRaisesRegex(ValueError, "contents withheld"),
        ):
            gate.scan_history("base", "head")

    def test_independent_gold_is_private_even_when_renamed(self):
        empty_gold = b'{"schema":"chiron.scholarship-gold/1","partition":"independent","cases":[]}'
        with self.assertRaisesRegex(ValueError, "Custodian-only"):
            gate.guard_gold("receipt.txt", empty_gold)
        gate.guard_gold("synthetic.json", empty_gold.replace(b"independent", b"synthetic"))
        gate.guard_gold("predictions.json", empty_gold.replace(b"gold/1", b"prediction/1"))
        with self.assertRaises(ValueError):
            gate.review_path("local/.env.production")
        gate.review_path("local/.env.example")

    def test_different_push_destination_stops_before_fetch_or_push(self):
        origin = "https://github.com/" + gate.REPO + ".git"
        with (
            patch.object(gate, "git", side_effect=[origin, "https://example.org/mirror.git"]),
            patch.object(gate, "run") as invoke,
            self.assertRaisesRegex(ValueError, "destination"),
        ):
            gate.current_target()
        invoke.assert_not_called()
