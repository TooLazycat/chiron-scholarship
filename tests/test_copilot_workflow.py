import tempfile
import unittest
from pathlib import Path

from chiron.application_copilot import ApplicationCopilot, _check_coverage
from chiron.core import ChironError
from chiron.service import Chiron


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.chiron = Chiron(Path(self.tmp.name))
        self.token = self.chiron.memory.create_account()["token"]
        self.copilot = ApplicationCopilot(self.chiron, self.token)
        self.notice = "기업명: 합성연구소\n모집 직무: 측정\n필수 자격: 재학생\n공식 지원 경로: https://example.org/apply"
        self.chiron.memory.put_profile(self.token, {"enrollment": "enrolled"}, expected_version=0)

    def test_resume_revision_and_corrected_notice(self):
        started = self.copilot.start("job", self.notice, synthetic=True)
        analyzed = self.copilot.analyze("job", expected_version=started["version"])
        self.assertEqual(analyzed["eligibility"]["status"], "ELIGIBLE")
        reopened = ApplicationCopilot(Chiron(Path(self.tmp.name)), self.token)
        self.assertEqual(
            [e["state"] for e in reopened.status("job")["history"]],
            ["DISCOVERED", "ELIGIBILITY_REVIEW", "REQUIREMENTS_ANALYZED"],
        )
        with self.assertRaises(ChironError):
            reopened.select("job", expected_version=started["version"])
        self.chiron.memory.put_profile(self.token, {"enrollment": "leave"}, expected_version=1)
        self.assertIn("profile_changed", reopened.status("job")["stale_reasons"])
        refreshed = reopened.analyze("job")
        self.assertEqual(refreshed["eligibility"]["status"], "INELIGIBLE")
        updated = reopened.update_notice("job", self.notice + "\n우대 조건: 분석")
        self.assertNotIn("job", updated)
        with self.assertRaises(ChironError):
            reopened.ready("job")
        with self.assertRaises(ChironError):
            reopened.confirm_submission("job", confirmed=True)

    def test_local_owner_and_accounts_are_isolated(self):
        self.copilot.start("same", self.notice)
        token_file = Path(self.tmp.name) / "client.token"
        self.chiron.memory.grant_client(self.token, "test-client", "read_write", token_file)
        with self.assertRaises(ChironError):
            ApplicationCopilot(self.chiron, token_file.read_text().strip()).status("same")
        other = ApplicationCopilot(self.chiron, self.chiron.memory.create_account()["token"])
        with self.assertRaises(ChironError):
            other.status("same")
        other.start("same", self.notice, synthetic=True)
        self.assertFalse(self.copilot.status("same")["synthetic"])
        with self.assertRaises(ChironError):
            self.copilot.attest_form("same", source_url="https://example.org/apply", reviewed=True)

    def test_notice_and_actual_attachment_and_fields_must_agree(self):
        from chiron.job_application import analyze_job

        job = analyze_job(self.notice + "\n필수 입력 항목: 연락처\n제출 서류: 이력서 PDF")
        schema = {"fields": [{"key": "upload", "kind": "file", "label": "이력서"}]}
        receipt = {
            "status": "FORM_FILLED",
            "verified_fields": ["upload"],
            "manual_fields": [],
            "issues": [],
        }
        data = {
            "job": job,
            "packet": {"files": [{"kind": "resume", "format": "docx", "size_bytes": 100}]},
        }
        _check_coverage(data, receipt, schema, {"upload": {"document": "resume", "format": "docx"}})
        self.assertEqual(receipt["status"], "VERIFICATION_REQUIRED")
        self.assertIn("attachment_requirement_mismatch:upload", receipt["issues"])
        self.assertIn("required_input_not_verified:연락처", receipt["issues"])

    def test_certification_review_invalidates_even_before_selection(self):
        self.copilot.start("cert", self.notice)
        self.copilot.analyze("cert")
        folder = Path(self.tmp.name)
        file = folder / "credential.md"
        file.write_text("보유 자격증: ADsP", encoding="utf8")
        self.copilot.portfolio.import_file(self.token, file, kind="credentials")
        fact = next(
            f
            for f in self.copilot.portfolio.inventory(self.token)["facts"]
            if f["field"] == "certifications"
        )
        self.copilot.portfolio.review_fact(
            self.token, fact["id"], status="user_confirmed", expected_version=fact["version"]
        )
        self.assertIn("profile_changed", self.copilot.status("cert")["stale_reasons"])
        with self.assertRaises(ChironError):
            self.copilot.select("cert")
