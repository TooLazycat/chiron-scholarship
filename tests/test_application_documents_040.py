import hashlib
import importlib.util
import json
import runpy
import tempfile
import unittest
from pathlib import Path

from chiron import application_documents as packets
from chiron import application_render as render
from chiron.job_application import analyze_job


def sample():
    job = analyze_job(
        "기업명: 모의전력\n모집 직무: 계측 장비 검증\n"
        "Q1: 계측 중 문제 해결 과정을 설명해 주세요. (300자 이내)\n"
        "제출 서류: 이력서 PDF 2MB 이하"
    )
    exp = {
        "id": "lab",
        "version": 2,
        "status": "user_confirmed",
        "title": "배전 실험",
        "action": "제가 계측 데이터를 비교하여 오류 3건을 확인했습니다.",
        "team_result": "팀이 오류 사례 12건을 모았습니다.",
        "role": "측정 담당",
        "period": "2025년 3월",
        "tags": ["계측"],
        "fact_ids": ["fact-action"],
    }
    selection = {"experience_id": "lab", "source_version": 2}
    return job, exp, [selection | {"question_id": "q1"}], [selection]


class DocumentPolicyTests(unittest.TestCase):
    def test_attachment_intersection_applies_to_one_real_file(self):
        job = analyze_job(
            "제출 서류: 이력서 DOCX\n제출 서류: 직무기술서 PDF\n파일 제한: PDF 1MB 이하"
        )
        self.assertEqual(packets.required_document_kinds(job), ["resume", "experience"])
        self.assertFalse(packets.attachment_matches(job, "resume", "docx", 50_000))
        self.assertFalse(packets.attachment_matches(job, "resume", "pdf", 50_000))
        self.assertTrue(packets.attachment_matches(job, "experience", "pdf", 1_000_000))
        self.assertFalse(packets.attachment_matches(job, "experience", "pdf", 1_000_001))

    def test_blind_and_unverified_facts_remain_blocked(self):
        job, exp, assignments, role = sample()
        job["blind_rules"] = ["학교명과 인적 사항을 적지 마세요."]
        exp["action"] = "모의대학교에서 제가 계측 기록을 검토했습니다."
        identity = {
            "id": "synthetic-name",
            "version": 1,
            "status": "user_confirmed",
            "usable": True,
            "field": "name",
            "value": "합성인물",
            "origin": "extracted",
        }
        report = packets._compose(job, [exp], assignments, role, [identity], True, None)
        self.assertIn("blind_violation", {i["code"] for i in report[-1]})
        self.assertNotIn("합성인물", str(report[0]))
        exp["status"] = "revoked"
        report = packets._compose(job, [exp], assignments, role, [], False, None)
        self.assertNotIn("계측 기록", str(report[0]))
        self.assertIn("missing_answer", {i["code"] for i in report[-1]})

    def test_independent_character_and_byte_limits_no_clipping(self):
        job, exp, assignments, role = sample()
        job["questions"][0]["limits"] = {"characters": 300, "utf8_bytes": 5}
        docs, answers, *_, issues = packets._compose(job, [exp], assignments, role, [], False, None)
        self.assertEqual(answers["q1"], exp["action"])
        self.assertEqual(
            issues,
            [
                {
                    "code": "length_exceeded",
                    "question_id": "q1",
                    "unit": "utf8_bytes",
                    "observed": len(exp["action"].encode()),
                    "limit": 5,
                }
            ],
        )
        self.assertIn(("body", exp["action"]), docs["cover_letter"])


class DocumentFilesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(importlib.util.find_spec(x) for x in ("docx", "pypdf", "reportlab")):
            raise unittest.SkipTest("optional application-documents renderers are not installed")
        try:
            render.select_font({"sample": [("body", "한글")]})
        except ValueError as exc:
            raise unittest.SkipTest(str(exc)) from exc

    def test_freeform_cover_adds_confirmed_personal_results_and_reopens_rc1_packets(self):
        from unittest.mock import patch

        job, exp, _, matches = sample()
        job["questions"] = []
        exp["individual_result"] = "제가 재점검 절차 2개를 추가했습니다."
        with tempfile.TemporaryDirectory() as tmp:
            inputs = (Path(tmp), "career", job, [exp], [])
            opts = {"role_matches": matches}
            # Recreate the rc1 no-question layout and its unversioned manifest.
            original = packets._compose
            with patch.object(
                packets,
                "_compose",
                side_effect=lambda *a, **k: original(*a, **k, freeform_results=False),
            ):
                legacy = packets.generate_packet(*inputs, **opts)
            old_dir = Path(legacy["directory"])
            old_manifest = old_dir / "manifest.json"
            manifest = json.loads(old_manifest.read_text(encoding="utf-8"))
            del manifest["freeform_results"]
            old_manifest.write_text(json.dumps(manifest), encoding="utf-8")
            old_bytes = (old_dir / "cover_letter.docx").read_bytes()
            self.assertTrue(packets.verify_packet(old_dir, job, [exp], [], **opts)["verified"])
            self.assertNotIn(
                exp["individual_result"], render.readback(old_dir / "cover_letter.docx")
            )

            current = packets.generate_packet(*inputs, **opts)
            directory = Path(current["directory"])
            self.assertTrue(packets.verify_packet(directory, job, [exp], [], **opts)["verified"])
            self.assertEqual((old_dir / "cover_letter.docx").read_bytes(), old_bytes)
            for suffix in ("docx", "pdf"):
                text = "".join(render.readback(directory / ("cover_letter." + suffix)).split())
                for field in ("action", "individual_result"):
                    self.assertIn("".join(exp[field].split()), text)
                self.assertNotIn("".join(exp["team_result"].split()), text)
            self.assertFalse(current["answers"])

    def test_eight_files_reopen_provenance_and_revocation(self):
        from docx import Document
        from pypdf import PdfReader

        job, exp, assignments, role = sample()
        source = {
            "id": "fact-action",
            "version": 1,
            "field": "action",
            "usable": True,
            "source_id": "doc01",
            "source_version": 1,
            "locator": "line:3",
        }
        identity = {
            "id": "personal-name",
            "version": 1,
            "field": "name",
            "usable": True,
            "status": "user_confirmed",
            "origin": "extracted",
            "value": "합성인물",
        }
        opts = {"role_matches": role, "profile_facts": [identity], "evidence_facts": [source]}
        with tempfile.TemporaryDirectory() as temp:
            packet = packets.generate_packet(temp, "synthetic", job, [exp], assignments, **opts)
            self.assertEqual(packet["issues"], [])
            self.assertEqual(len(packet["files"]), 8)
            manifest = json.loads((Path(packet["directory"]) / "manifest.json").read_text())
            self.assertTrue(
                any(
                    s["locator"] == "line:3"
                    for claim in manifest["claims"]
                    for s in claim["sources"]
                )
            )
            for item in packet["files"]:
                path = Path(item["path"])
                self.assertIn(exp["action"], render.readback(path).replace("\n", " "))
                if item["format"] == "pdf":
                    fonts = PdfReader(path).pages[0]["/Resources"]["/Font"].get_object()
                    self.assertTrue(
                        any(
                            "/FontFile2" in f.get_object().get("/FontDescriptor", {})
                            for f in fonts.values()
                        )
                    )
            cv = Path(packet["directory"]) / "resume.docx"
            self.assertIn(identity["value"], render.readback(cv))
            audit = packets.verify_packet(packet["directory"], job, [exp], assignments, **opts)
            self.assertTrue(audit["verified"])
            changed = packets.verify_packet(
                packet["directory"], job, [exp | {"version": 3}], assignments, **opts
            )
            self.assertFalse(changed["verified"])
            document = Document(cv)
            self.assertEqual(document.paragraphs[0].style.name, "Title")
            self.assertIn(
                exp["title"], [p.text for p in document.paragraphs if p.style.name == "Heading 1"]
            )
            rows = [row for table in document.tables for row in table.rows]
            action = next(row for row in rows if row.cells[0].text == "수행 내용:")
            self.assertEqual(action.cells[1].text, exp["action"])
            action.cells[1].text = "제가 오류 300건을 수정했습니다."
            document.save(cv)
            changed = packets.verify_packet(packet["directory"], job, [exp], assignments, **opts)
            self.assertIn("rendered_text_mismatch", {i["code"] for i in changed["issues"]})

    def test_task_gate_reopens_printed_table_evidence_and_rejects_substituted_cells(self):
        from docx import Document

        evaluator = Path(__file__).resolve().parents[1] / "verification/copilot-040/evaluate.py"
        check_file = runpy.run_path(str(evaluator))["check_file"]
        task = {"company": "합성 연구소", "role": "계측 담당"}
        evidence = "과전류 기록 17건의 경계 시각을 확인했습니다."
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "experience.docx"
            document = Document()
            document.add_paragraph("합성 연구소 / 계측 담당")
            cell = document.add_table(rows=1, cols=1).cell(0, 0)
            for value, expected in ((evidence, True), ("과전류 기록 18건을 확인했습니다.", False)):
                with self.subTest(expected=expected):
                    cell.text = value
                    document.save(path)
                    # A new valid file digest isolates the independent source-evidence check.
                    file = {
                        "format": "docx",
                        "path": path,
                        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    }
                    self.assertEqual(
                        check_file(file, task, [evidence]),
                        {
                            "company_role_readable": True,
                            "sha256_matches": True,
                            "contains_selected_evidence": expected,
                        },
                    )

    def test_user_docx_style_and_separate_resumable_revisions(self):
        from docx import Document
        from docx.shared import Pt

        job, exp, _, role = sample()
        job["questions"] = []
        with tempfile.TemporaryDirectory() as temp:
            template = Path(temp) / "owner-style.docx"
            doc = Document()
            doc.styles["Normal"].font.size = Pt(13)
            doc.add_paragraph("템플릿 안의 확인되지 않은 경력.")
            doc.save(template)
            original = template.read_bytes()
            options = {"role_matches": role, "template": template}
            first = packets.generate_packet(temp, "role1", job, [exp], [], **options)
            other = packets.generate_packet(temp, "role1", job, [exp], [], **options)
            self.assertNotEqual(first["directory"], other["directory"])
            self.assertTrue(first["verified"] and other["verified"])
            self.assertEqual(template.read_bytes(), original)
            cover = Path(other["directory"]) / "cover_letter.docx"
            self.assertEqual(Document(cover).paragraphs[-1].runs[0].font.size.pt, 13)
            self.assertNotIn("템플릿 안의", render.readback(cover))
            self.assertEqual(
                packets.verify_packet(first["directory"], job, [exp], [], **options)["issues"], []
            )

    def test_parent_symlink_cannot_redirect_an_export_or_audit(self):
        job, exp, assignments, role = sample()
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp) / "original"
            target.mkdir(mode=0o700)
            alias = Path(temp) / "alias"
            try:
                alias.symlink_to(target, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Cannot create this OS symlink: {exc}")
            with self.assertRaisesRegex(ValueError, "symbolic link"):
                packets.generate_packet(
                    alias / "nested", "app", job, [exp], assignments, role_matches=role
                )
            self.assertFalse((target / "nested").exists())
            with self.assertRaisesRegex(ValueError, "symbolic link"):
                packets.verify_packet(alias / "nested", job, [exp], assignments, role_matches=role)

    def test_failed_font_does_not_publish_output(self):
        job, exp, assignments, role = sample()
        with tempfile.TemporaryDirectory() as temp, self.assertRaisesRegex(ValueError, "TrueType"):
            try:
                packets.generate_packet(
                    temp,
                    "role1",
                    job,
                    [exp],
                    assignments,
                    role_matches=role,
                    font_path=Path(temp) / "missing.ttf",
                )
            finally:
                self.assertFalse((Path(temp) / "role1").exists())
