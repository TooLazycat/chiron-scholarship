import json
import unittest

from chiron.application_copilot import _check_coverage, _form_values
from chiron.application_form import discover_form, make_form_draft
from chiron.form_mapping import suggest_mapping

from .support import F


def fact(field, value, *, key=None, status="user_confirmed", origin="extracted", usable=True):
    return {
        "id": key or "fact-" + field,
        "field": field,
        "value": value,
        "status": status,
        "origin": origin,
        "usable": usable,
    }


class FormMappingTests(unittest.TestCase):
    def setUp(self):
        self.job = {
            "company": "합성 정보원",
            "role": "자료 분석",
            "attachments": ["이력서 PDF"],
            "attachment_rules": [{"text": "이력서 PDF", "formats": ["pdf"]}],
            "questions": [
                {"id": "q2", "prompt": "직접 맡은 역할은?"},
                {"id": "q1", "prompt": "사례를 설명하세요. (500자 이내)"},
            ],
        }
        pdf = F / "portable-korean-notice.pdf"
        self.packet = {
            "answers": {"q1": "합성 데이터로 실험했습니다.", "q2": "자료를 분류했습니다."},
            "files": [
                {
                    "kind": "resume",
                    "format": "pdf",
                    "size_bytes": pdf.stat().st_size,
                    "path": str(pdf),
                },
                {"kind": "resume", "format": "docx", "size_bytes": 2000, "path": "unused.docx"},
            ],
        }
        self.inventory = {
            "facts": [
                fact("name", "합성 이름"),
                fact("email", "sample@example.org"),
                fact("phone", "000-000-0000"),
            ]
        }
        self.form = """<form><fieldset><legend>지원자 정보</legend>
           <label>성명 (필수)<input name="applicant" required></label>
           <label>이메일<input name="address" type="email" required></label>
           <label>휴대전화 번호<input name="mobile" type="tel" required></label></fieldset>
           <label>모집 직무<select name="track" required><option value="">선택</option>
             <option value="analyst">자료 분석</option><option value="engineer">설계</option></select></label>
           <label>자기소개서 문항 2<textarea name="essayB" required></textarea></label>
           <label>사례를 설명하세요.<textarea name="essayA" required></textarea></label>
           <label>이력서<input type="file" name="cv" required accept=".docx, application/pdf"></label>
           <label>개인정보 제공 동의<input name="ok" type="checkbox" required></label>
           <button name="final" type="submit">최종 제출</button></form>"""

    def propose(self, body):
        return suggest_mapping(
            discover_form("<form>" + body + "</form>"), self.job, self.packet, self.inventory
        )

    def test_fresh_form_maps_then_replays_existing_typed_bindings_without_writing(self):
        schema = discover_form(self.form)
        proposed = suggest_mapping(schema, self.job, self.packet, self.inventory)
        fields = proposed["mapping"]
        self.assertEqual(
            fields,
            {
                "applicant": {"fact": "fact-name"},
                "address": {"fact": "fact-email"},
                "mobile": {"fact": "fact-phone"},
                "track": {"value": "analyst"},
                "essayB": {"question": "q2"},
                "essayA": {"question": "q1"},
                "cv": {"document": "resume", "format": "pdf"},
            },
        )
        self.assertEqual(proposed["unresolved"], [])
        self.assertEqual(proposed["manual_fields"], ["final", "ok"])
        self.assertNotIn("sample@example.org", json.dumps(proposed))
        self.assertEqual(suggest_mapping(schema, self.job, self.packet, self.inventory), proposed)
        data = {"job": self.job, "packet": self.packet}
        values, uploads, ids = _form_values(data, fields, self.inventory)
        self.assertEqual(set(ids), {"fact-name", "fact-email", "fact-phone"})
        draft = make_form_draft(self.form, values, uploads, attachment_root=F)
        self.assertEqual(draft["schema_sha256"], schema["schema_sha256"])
        receipt = {
            "status": "FORM_FILLED",
            "verified_fields": list(fields),
            "manual_fields": proposed["manual_fields"],
            "issues": [],
        }
        _check_coverage(data, receipt, schema, fields)
        self.assertEqual(receipt["issues"], [])

    def test_ambiguous_identity_and_other_people_are_left_to_owner(self):
        self.inventory["facts"] += [
            fact("email", "other@example.org", key="other"),
            fact("name", "무관", key="candidate", status="proposed"),
        ]
        report = self.propose("""<label>이메일<input name="contact" type="email"></label>
                 <fieldset><legend>비상 연락처</legend><label>이름<input name="backup"></label></fieldset>
                 <label>성명<input name="phone"></label>
                 <label>이름<input name="primary"></label>
                 <label>보호자 전화번호<input name="anon" type="tel"></label>""")
        self.assertEqual(report["mapping"], {"primary": {"fact": "fact-name"}})
        self.assertEqual(
            {r["key"] for r in report["unresolved"]}, {"contact", "backup", "phone", "anon"}
        )
        self.inventory["facts"] = [fact("name", "확인 전", origin="inferred")]
        report = self.propose('<label>성명<input name="x" required></label>')
        self.assertEqual(
            report["unresolved"][0],
            {"key": "x", "required": True, "reason": "no_confirmed_identity_fact"},
        )
        self.inventory["facts"] = [fact("name", "합성")]
        self.job["blind_rules"] = ["이름과 학교명 기입 금지"]
        report = self.propose('<label>성명<input name="x"></label>')
        self.assertEqual(report["unresolved"][0]["reason"], "blind_rule_review")

    def test_duplicate_questions_mismatched_identity_and_empty_answer_stay_unmapped(self):
        body = (
            '<label>문항 1<textarea name="q2"></textarea></label>'
            '<label>문항 2<textarea name="x"></textarea></label>'
            '<label>직접 맡은 역할은?<textarea name="y"></textarea></label>'
            '<label>답변<textarea name="free"></textarea></label>'
        )
        report = self.propose(body)
        self.assertFalse(report["mapping"])
        self.assertEqual({row["key"] for row in report["unresolved"]}, {"q2", "x", "y", "free"})
        self.packet["answers"]["q1"] = ""
        report = self.propose('<label>문항 1<textarea name="x"></textarea></label>')
        self.assertEqual(report["unresolved"][0]["reason"], "question_answer_unavailable")
        self.packet["answers"]["q1"] = "🎉"
        report = self.propose('<label>문항 1<textarea name="x" maxlength="1"></textarea></label>')
        self.assertEqual(report["unresolved"][0]["reason"], "field_length_limit")

    def test_no_selection_without_matching_role_and_skip_inactive_conditional_text(self):
        report = self.propose("""<label>모집 직무<select name="role"><option value="a">자료 분석</option>
                 <option value="b">설계</option></select></label>
                 <label>문항 1<textarea name="x" data-chiron-when="role" data-chiron-equals="b"></textarea></label>
                 <label>지원 경로<select name="route"><option value="normal">일반</option></select></label>""")
        self.assertEqual(report["mapping"], {"role": {"value": "a"}})
        self.assertEqual(report["inactive_fields"], ["x"])
        self.assertEqual(report["unresolved"][0]["key"], "route")
        report = self.propose(
            '<label>모집 직무<select name="role"><option value="x">자료 분석</option>'
            '<option value="y">자료 분석</option></select></label>'
        )
        self.assertEqual(report["unresolved"][0]["reason"], "no_unique_matching_choice")

    def test_role_and_prompt_punctuation_cannot_change_the_meaning_of_a_match(self):
        self.job["role"] = "C++ 개발"
        self.job["questions"] = [{"id": "q1", "prompt": "C# 경험은?"}]
        report = self.propose(
            '<label>직무<select name="role"><option value="other">C# 개발</option></select></label>'
            '<label>C++ 경험은?<textarea name="essay"></textarea></label>'
        )
        self.assertFalse(report["mapping"])

    def test_file_choice_honors_both_sources_and_never_swaps_in_generated_resume_for_evidence(self):
        self.job["attachment_rules"] = []
        self.job["attachments"] = []
        report = self.propose("""<label>이력서<input name="choose" type="file" accept=".docx,.pdf"></label>
                 <label>이력서 PDF<input name="tiny" type="file" data-max-bytes="1"></label>
                 <label>이력서에 기재한 자격증 증빙<input name="cert" type="file" accept=".pdf"></label>
                 <label>이력서 PDF<input name="one" type="file" accept=".pdf"></label>""")
        self.assertEqual(report["mapping"], {"one": {"document": "resume", "format": "pdf"}})
        self.assertEqual({i["key"] for i in report["unresolved"]}, {"choose", "tiny", "cert"})

    def test_unusable_schema_returns_no_bindings(self):
        report = self.propose('<label>이름<input name="collision"></label><input name="collision">')
        self.assertFalse(report["mapping"])
        self.assertIn("duplicate_key:collision", report["issues"])
        self.assertTrue(all(i["reason"] == "schema_requires_review" for i in report["unresolved"]))
