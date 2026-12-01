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
