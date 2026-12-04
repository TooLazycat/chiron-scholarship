import tempfile
import unittest
from pathlib import Path

from chiron.application_form import (
    discover_form,
    fill_local_form,
    make_form_draft,
    resume_local_form,
)

FIXTURES = Path(__file__).parent / "fixtures" / "application_forms"


class FormFixture:
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.root = Path(self.work.name)
        self.file = self.root / "portfolio.txt"
        self.file.write_text("합성 기록집", encoding="utf-8")
        self.files = {"portfolio": self.file}
        self.html = (FIXTURES / "operations.html").read_text(encoding="utf-8")
        self.schema = discover_form(self.html)
        self.values = {
            "alias": "합성 표기",
            "track": "qa",
            "answer": "분류 기준을 정리했다.",
            "check": "표본을 대조했다.",
        }

    def fill(self, html=None, **kwargs):
        html = self.html if html is None else html
        return fill_local_form(
            html,
            kwargs.pop("values", self.values),
            kwargs.pop("files", self.files),
            expected_schema=kwargs.pop("expected_schema", discover_form(html)["schema_sha256"]),
            attachment_root=self.root,
            **kwargs,
        )


class FormTests(FormFixture, unittest.TestCase):
    def test_discover_native_constraints_and_manual_controls(self):
        self.assertEqual(self.schema["issues"], [])
        self.assertEqual(set(self.schema["manual_fields"]), {"privacy", "attestation", "final"})
        by_key = {item["key"]: item for item in self.schema["fields"]}
        self.assertTrue(by_key["alias"]["required"])
        self.assertEqual(by_key["track"]["options"], ["", "ops", "qa"])
        self.assertEqual(by_key["check"]["step"], "2")
        self.assertEqual(by_key["check"]["when"], "track")
        self.assertEqual(by_key["alias"]["label"], "직무 선택 표시 이름")

    def test_select_labels_exclude_disabled_options_and_context(self):
        html = """<form><fieldset><legend>직무 선택</legend><label>희망 직무
        <select name="role"><option value="">선택<option label="연구" value="r">분석
        <optgroup disabled><option value="x">보류</optgroup>
        <option disabled>차단</option><option>운영</select></label>
        <input name="experience" placeholder="주요 경험"></fieldset></form>"""
        role, experience = discover_form(html)["fields"]
        self.assertEqual(role["control_label"], "희망 직무")
        self.assertEqual(role["label"], "직무 선택 희망 직무")
        self.assertEqual(
            role["option_labels"],
            [
                {"value": "", "label": "선택"},
                {"value": "r", "label": "연구"},
                {"value": "운영", "label": "운영"},
            ],
        )
        self.assertEqual(experience["control_label"], "주요 경험")

    def test_changed_form_and_protected_actions_return_before_browser(self):
        changed = self.fill(
            html=self.html.replace('maxlength="40"', 'maxlength="30"'),
            expected_schema=self.schema["schema_sha256"],
        )
        self.assertEqual(changed["issues"], ["schema_changed"])
        report = self.fill(
            values={**self.values, "attestation": "서명", "privacy": "yes", "final": "go"}
        )
        self.assertEqual(
            set(report["issues"]),
            {
                "unmapped_or_protected:attestation",
                "unmapped_or_protected:privacy",
                "unmapped_or_protected:final",
            },
        )
        self.assertEqual(report["verified_fields"], [])

    def test_inactive_new_and_missing_required(self):
        self.assertIn(
            "inactive_field:check", self.fill(values={**self.values, "track": "ops"})["issues"]
        )
        self.assertIn(
            "missing_required:check",
            self.fill(values={k: v for k, v in self.values.items() if k != "check"})["issues"],
        )
        self.assertIn(
            "missing_required:alias", self.fill(values={"track": "ops", "answer": "기록"})["issues"]
        )
        self.assertIn("missing_required:portfolio", self.fill(files={})["issues"])
        self.assertIn(
            "invalid_choice:track", self.fill(values={**self.values, "track": "unlisted"})["issues"]
        )
        self.assertIn(
            "length_limit:answer", self.fill(values={**self.values, "answer": "😀" * 21})["issues"]
        )

    def test_user_file_remains_within_approved_root(self):
        with tempfile.TemporaryDirectory() as other:
            external = Path(other) / "report.txt"
            external.write_text("외부", encoding="utf-8")
            report = self.fill(files={"portfolio": external})
            self.assertIn("attachment_scope:portfolio", report["issues"])
        fake_pdf = self.root / "report.pdf"
        fake_pdf.write_bytes(b"This is not a PDF")
        self.assertIn(
            "attachment_type:portfolio", self.fill(files={"portfolio": fake_pdf})["issues"]
        )
        mismatched = self.html.replace('accept=".txt,.pdf,.docx"', 'accept=".docx"')
        self.assertIn("attachment_type:portfolio", self.fill(mismatched)["issues"])
        oversized = self.html.replace(
            'accept=".txt,.pdf,.docx"', 'accept=".txt" data-max-bytes="3"'
        )
        self.assertIn("attachment_size:portfolio", self.fill(oversized)["issues"])

    def test_draft_resume_withdrawal_and_new_shape(self):
        draft = make_form_draft(self.html, self.values, self.files, attachment_root=self.root)
        self.assertEqual(draft["attachments"]["portfolio"]["path"], "portfolio.txt")
        self.assertNotIn(str(self.root), str(draft))
        partial = make_form_draft(self.html, {"alias": "합성"}, {}, attachment_root=self.root)
        self.assertIn(
            "missing_required:track",
            resume_local_form(self.html, partial, attachment_root=self.root)["issues"],
        )
        self.file.write_text("수정한 자료", encoding="utf-8")
        self.assertEqual(
            resume_local_form(self.html, draft, attachment_root=self.root)["issues"],
            ["draft_changed"],
        )
        updated = self.html.replace('maxlength="20"', 'maxlength="21"')
        self.assertEqual(
            resume_local_form(updated, draft, attachment_root=self.root)["issues"],
            ["schema_changed"],
        )

    def test_ambiguous_and_legal_labeled_controls_fail_closed(self):
        html = """<form><input name="one"><input name="one"><fieldset>
          <legend>법적 확인</legend><input name="x"></fieldset><button name="done">Go</button></form>"""
        schema = discover_form(html)
        self.assertIn("duplicate_key:one", schema["issues"])
        self.assertIn("x", schema["manual_fields"])
        with self.assertRaises(ValueError):
            make_form_draft(html, {"x": "yes"}, {}, attachment_root=self.root)

    def test_unexpected_embedded_navigation_is_rejected(self):
        html = '<meta http-equiv="refresh" content="0; url=https://example.invalid">' + self.html
        self.assertIn("active_navigation", self.fill(html)["issues"])
        self.assertIn(
            "unsupported_embedded_content", self.fill("<iframe></iframe>" + self.html)["issues"]
        )
