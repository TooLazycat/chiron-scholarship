"""Run against a real, sandboxed browser. Missing browsers fail this gate."""

import os
import sys
import unittest
from pathlib import Path

from chiron.application_form import make_form_draft, resume_local_form, review_form

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.test_application_form import FIXTURES, FormFixture  # noqa: E402


class OfflineBrowserGate(FormFixture, unittest.TestCase):
    def test_browser_replays_two_forms_stops_at_review_and_rejects_mismatch(self):
        engine = os.environ.get("CHIRON_FORM_BROWSER", "chromium")
        for fixture in ("research.html", "operations.html"):
            with self.subTest(fixture=fixture):
                html = (FIXTURES / fixture).read_text(encoding="utf-8")
                values = dict(self.values)
                if fixture == "research.html":
                    values.pop("check")
                values["answer"] = "대조한 <합성> 표본"
                draft = make_form_draft(html, values, self.files, attachment_root=self.root)
                report = resume_local_form(
                    html, draft, attachment_root=self.root, browser_engine=engine
                )
                self.assertEqual(report["issues"], [])
                self.assertEqual(report["status"], "FORM_FILLED")
                self.assertEqual(set(report["verified_fields"]), set(values) | {"portfolio"})
                self.assertEqual(
                    report["verified_steps"], ["1", "2"] if fixture == "operations.html" else ["1"]
                )
                self.assertEqual(report["submission_attempts"], 0)
                self.assertIs(report["manual_fields_unchanged"], True)
                self.assertEqual(
                    report["review_step"], "3" if fixture == "operations.html" else "1"
                )
                self.assertEqual(set(report["manual_fields"]), {"privacy", "attestation", "final"})
                review = review_form(html, values, self.files, report, attachment_root=self.root)
                self.assertIn("&lt;합성&gt;", review)
                self.assertNotIn("<form", review)
                with self.assertRaises(ValueError):
                    review_form(
                        html,
                        {**values, "answer": "수정"},
                        self.files,
                        report,
                        attachment_root=self.root,
                    )
        other = {k: v for k, v in self.values.items() if k != "check"}
        other["track"] = "ops"
        self.assertEqual(self.fill(values=other, browser_engine=engine)["issues"], [])
        invalid = '<form><input name="email" type="email" required><button>제출</button></form>'
        report = self.fill(
            invalid, values={"email": "invalid-address"}, files={}, browser_engine=engine
        )
        self.assertIn("readback_mismatch:email", report["issues"])
        self.assertEqual(report["status"], "VERIFICATION_REQUIRED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
