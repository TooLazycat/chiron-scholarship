import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from chiron.application_copilot import ApplicationCopilot
from chiron.application_polish import checked_phrase
from chiron.core import ChironError, digest
from chiron.service import Chiron

ORIGINAL = "점검표를 사용하여 파형 표본 12건을 검토하였습니다."
POLISHED = "점검표를 사용해 파형 표본 12건을 검토했습니다."
NOTICE = (
    "기업명: 합성계측사\n모집 직무: 파형 점검\n주요 업무: 파형 표본 점검\n"
    "필수 자격: 재학생\nQ1: 파형 표본을 검토한 경험을 설명하세요. (350자 이내)\n"
    "공식 지원 경로: https://example.org/synthetic-application"
)


class WordingTests(unittest.TestCase):
    def test_supported_prose_changes_preserve_exact_content(self):
        self.assertEqual(checked_phrase(ORIGINAL, POLISHED), POLISHED)
        self.assertEqual(
            checked_phrase("먼저 비교를 하였습니다.", "먼저 비교했습니다."),
            "먼저 비교했습니다.",
        )

    def test_duration_ownership_acquisition_numbers_and_unsupported_paraphrase(self):
        for original, changed in (
            (ORIGINAL, POLISHED.replace("12건", "21건")),
            ("팀은 시험에 참여했습니다.", "저는 시험에 참여했습니다."),
            ("2025년 3월부터 활동했습니다.", "2024년 3월부터 활동했습니다."),
            ("자격증 취득을 준비했습니다.", "자격증을 취득했습니다."),
            ("12건을 검토하지 않았습니다.", "12건을 검토했습니다."),
            (ORIGINAL, "검토를 주도했습니다."),
            (
                "“확인하였습니다.”라는 문구를 인용했습니다.",
                "“확인했습니다.”라는 문구를 인용했습니다.",
            ),
        ):
            with self.subTest(changed=changed), self.assertRaises(ChironError):
                checked_phrase(original, changed)


@unittest.skipUnless(
    all(importlib.util.find_spec(module) for module in ("docx", "reportlab", "pypdf")),
    "optional application-documents renderers are not installed",
)
class PolishWorkflowTests(unittest.TestCase):
    def test_local_handoff_preserved_files_verified_replay_and_revocation(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp).resolve()
            service = Chiron(folder / "data")
            token = service.memory.create_account()["token"]
            service.memory.put_profile(token, {"enrollment": "enrolled"}, expected_version=0)
            app = ApplicationCopilot(service, token)
            source = folder / "example.md"
            source.write_text(
                "이메일: mock@example.org\n## 파형 점검 실습\n역할: 점검 담당\n행동: "
                + ORIGINAL
                + "\n팀 성과: 팀은 점검 기준을 정리하였습니다.\n",
                encoding="utf8",
            )
            app.portfolio.import_file(token, source, kind="portfolio")
            for f in app.portfolio.inventory(token)["facts"]:
                app.portfolio.review_fact(
                    token, f["id"], status="user_confirmed", expected_version=1
                )
            app.start("sample", NOTICE, synthetic=True)
            app.analyze("sample")
            app.select("sample")
            base = app.generate("sample")
            before = {
                f["path"]: digest(Path(f["path"]).read_bytes()) for f in base["packet"]["files"]
            }
            local = app.polish_handoff("sample", kinds=["cover_letter"], question_ids=["q1"])
            self.assertNotIn("mock@example.org", json.dumps(local))
            self.assertEqual(local["requested_skill"], "im-poet")
            action = next(item for item in local["phrases"] if item["text"] == ORIGINAL)
            self.assertTrue(action["sources"][0]["locator"])
            proposal = local["proposal_template"] | {
                "edits": [{"id": action["id"], "text": POLISHED}]
            }
            bad = proposal | {
                "edits": [{"id": action["id"], "text": POLISHED.replace("12건", "18건")}]
            }
            with self.assertRaises(ChironError):
                app.apply_polish("sample", bad, confirmed=True)
            with self.assertRaises(ChironError):
                app.apply_polish("sample", proposal, confirmed=False)
            self.assertEqual(app.status("sample")["version"], base["version"])
            changed = app.apply_polish("sample", proposal, confirmed=True)
            self.assertNotEqual(changed["packet"]["directory"], base["packet"]["directory"])
            self.assertEqual(changed["state"], "DOCUMENTS_GENERATED")
            self.assertIn(POLISHED, changed["packet"]["answers"]["q1"])
            self.assertEqual(before, {path: digest(Path(path).read_bytes()) for path in before})
            audit = app.verify("sample")
            self.assertEqual((audit["state"], audit["issues"]), ("DOCUMENTS_VERIFIED", []))
            from chiron.application_render import readback

            for f in changed["packet"]["files"]:
                if f["kind"] == "cover_letter":
                    self.assertIn(
                        "".join(POLISHED.split()), "".join(readback(Path(f["path"])).split())
                    )
            with self.assertRaises(ChironError):
                app.apply_polish("sample", proposal, confirmed=True)
            all_kinds = app.polish_handoff(
                "sample", kinds=["resume", "experience", "portfolio", "cover_letter"]
            )
            self.assertEqual(
                {r["kind"] for r in all_kinds["phrases"]},
                {"resume", "experience", "portfolio", "cover_letter"},
            )
            ref = action["sources"][0]
            app.portfolio.review_fact(
                token, ref["id"], status="revoked", expected_version=ref["version"]
            )
            self.assertEqual(app.status("sample")["state"], "VERIFICATION_REQUIRED")
            with self.assertRaises(ChironError):
                app.polish_handoff("sample")
