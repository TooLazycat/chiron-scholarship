import importlib.util
import json
import os
import stat
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from chiron import application_workflow
from chiron.application_copilot import ApplicationCopilot
from chiron.application_workflow import prepare_application
from chiron.cli import parser
from chiron.copilot_cli import execute
from chiron.core import ChironError
from chiron.service import Chiron
from tests.test_application_polish import NOTICE, ORIGINAL


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.data = self.root / "data"
        self.service = Chiron(self.data)
        self.token = self.service.memory.create_account()["token"]
        self.app = ApplicationCopilot(self.service, self.token)
        self.service.memory.put_profile(self.token, {"enrollment": "enrolled"}, expected_version=0)

    def register_portfolio(self):
        file = self.root / "common.md"
        file.write_text(
            "이메일: private@example.org\n## 파형 점검 실습\n역할: 점검 담당\n행동: " + ORIGINAL,
            encoding="utf8",
        )
        self.app.portfolio.import_file(self.token, file, kind="portfolio")
        for fact in self.app.portfolio.inventory(self.token)["facts"]:
            self.app.portfolio.review_fact(
                self.token, fact["id"], status="user_confirmed", expected_version=fact["version"]
            )

    def test_missing_renderer_checkpoints_and_does_not_share_source_or_submit(self):
        self.register_portfolio()
        file = self.root / "notice.txt"
        file.write_text(
            NOTICE.replace("합성계측사", "<script>demo</script>")
            + "\n전형 절차: 활동 증빙을 첨부하세요.",
            encoding="utf8",
        )
        opts = parser().parse_args(["copilot", "prepare", "--notice", str(file), "--synthetic"])
        failure = ChironError("DOCUMENT_RENDERERS_REQUIRED", "unavailable")
        with patch.object(ApplicationCopilot, "generate", side_effect=failure):
            result = execute(self.service, self.token, opts)
            resumed = prepare_application(
                ApplicationCopilot(Chiron(self.data), self.token), result["id"]
            )
        self.assertEqual(resumed, result)
        self.assertEqual(result["state"], "MATERIALS_SELECTED")
        self.assertEqual(result["issues"], ["DOCUMENT_RENDERERS_REQUIRED"])
        self.assertFalse(result["documents"])
        summary = json.dumps(result, ensure_ascii=False)
        self.assertNotIn("private@example.org", summary)
        self.assertNotIn(ORIGINAL, summary)
        path = Path(result["review_file"])
        html = path.read_text("utf8")
        self.assertIn("&lt;script&gt;demo&lt;/script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("<form", html)
        self.assertIn("공고에서 읽은 필수 조건</h3><ul><li>재학생</li>", html)
        self.assertIn("확인된 우대 조건이 없습니다", html)
        self.assertIn("실제 제출할 종류와 형식", html)
        self.assertIn("전형 안내 원문에서 읽은 항목</h3><ul><li>활동 증빙을 첨부하세요.</li>", html)
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        with self.assertRaisesRegex(ChironError, "different inputs"):
            prepare_application(self.app, result["id"], notice_text=NOTICE)
        path.write_text("changed", encoding="utf8")
        with (
            patch.object(ApplicationCopilot, "generate", side_effect=failure),
            self.assertRaisesRegex(ChironError, "modified"),
        ):
            prepare_application(self.app, result["id"])

    @unittest.skipUnless(
        all(importlib.util.find_spec(module) for module in ("docx", "reportlab", "pypdf")),
        "optional application-documents renderers are not installed",
    )
    def test_retries_reuse_real_packets_missing_information_then_renewal(self):
        self.register_portfolio()
        notice = NOTICE.replace("재학생", "TOEIC 780점 이상")

        # Two independent clients start the same job. Only one packet is published.
        def run(_):
            return prepare_application(
                ApplicationCopilot(Chiron(self.data), self.token),
                notice_text=notice,
                synthetic=True,
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            first, retry = executor.map(run, range(2))
        self.assertEqual(first, retry)
        self.assertEqual(first["state"], "VERIFICATION_REQUIRED")
        self.assertEqual(first["questions"][0]["field"], "language_score")
        self.assertEqual(len(first["documents"]), 8)
        paths = [Path(doc["path"]) for doc in first["documents"]]
        self.assertEqual(len(list(paths[0].parents[2].glob("v*/documents"))), 1)
        self.service.memory.put_eligibility_context(
            self.token, {"language_score": {"TOEIC": 800}}, expected_version=0, confirmed=True
        )
        ready = prepare_application(self.app, first["id"])
        self.assertEqual(ready["state"], "DOCUMENTS_VERIFIED")
        self.assertEqual(ready["eligibility"], "ELIGIBLE")
        self.assertNotEqual(ready["documents"][0]["path"], str(paths[0]))
        self.assertTrue(all(path.is_file() for path in paths))
        self.assertEqual(prepare_application(self.app, first["id"]), ready)
        # Published source manifest tampering is grounds to regenerate a new revision.
        manifest = Path(ready["documents"][0]["path"]).parent / "manifest.json"
        manifest.write_text("{}", encoding="utf8")
        repaired = prepare_application(self.app, first["id"])
        self.assertEqual(repaired["state"], "DOCUMENTS_VERIFIED")
        self.assertNotEqual(repaired["documents"], ready["documents"])
        self.assertNotIn("SUBMITTED_CONFIRMED", [e["state"] for e in repaired["steps"]])

    @unittest.skipUnless(
        all(importlib.util.find_spec(module) for module in ("docx", "reportlab", "pypdf")),
        "optional application-documents renderers are not installed",
    )
    def test_revocation_during_review_publication_revalidates_the_packet(self):
        self.register_portfolio()
        first = prepare_application(self.app, notice_text=NOTICE, synthetic=True)
        self.assertEqual(first["state"], "DOCUMENTS_VERIFIED")
        publish = application_workflow._review
        revoked = False

        def publish_after_owner_change(app, data, result):
            nonlocal revoked
            if not revoked:
                revoked = True
                for fact in app.portfolio.inventory(self.token)["facts"]:
                    app.portfolio.review_fact(
                        self.token, fact["id"], status="revoked", expected_version=fact["version"]
                    )
            return publish(app, data, result)

        with patch.object(application_workflow, "_review", side_effect=publish_after_owner_change):
            current = prepare_application(self.app, first["id"])
        self.assertEqual(current["state"], "VERIFICATION_REQUIRED")
        self.assertIn("missing_relevant_experience", current["issues"])
        self.assertNotEqual(first["documents"], current["documents"])

    @unittest.skipUnless(
        all(importlib.util.find_spec(module) for module in ("docx", "reportlab", "pypdf")),
        "optional application-documents renderers are not installed",
    )
    def test_missing_portfolio_recovers_after_owner_confirmation(self):
        first = prepare_application(self.app, "old", notice_text=NOTICE)
        self.assertEqual(first["state"], "VERIFICATION_REQUIRED")
        self.assertIn("missing_relevant_experience", first["issues"])
        self.register_portfolio()
        recovered = prepare_application(self.app, "old")
        self.assertEqual(recovered["state"], "DOCUMENTS_VERIFIED")
        self.assertNotEqual(recovered["documents"], first["documents"])
