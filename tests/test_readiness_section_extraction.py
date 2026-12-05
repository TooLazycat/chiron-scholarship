import json
import unittest

from chiron.core import EvidenceStatus
from chiron.matching import eligibility
from chiron.section_requirements import PREFIX

from .test_alpha_section_requirements import leaves
from .test_scoped_section_requirements import capture, opportunity


class PartialQualificationExtraction(unittest.TestCase):
    def test_application_selection_and_income_keep_distinct_scope(self):
        body = """외부 기관 실습생 선발
지원 자격
가. 2028-1학기 국가근로장학금에 선발된 휴학생
나. 교외 실습을 마친 학생 중 소득조사 결과 소득이 6분위 미만인 학생
허위 신청자는 선발 제외
3.선발인원 : 약 5명
접수기간 : 2028. 5. 1. ~ 5. 30.
가. 이후 학교가 연락합니다.
다. 최종 결과는 개별 통지합니다."""
        for wording, state in [
            ("선발된", "selected"),
            ("신청한", "applied"),
            ("참여 중인", "participating"),
        ]:
            with self.subTest(wording=wording):
                text = body.replace("선발된", wording)
                record = capture(text)
                fields = record.evidence
                outline = json.loads(fields["requirements_coverage"].value)
                self.assertEqual(outline["node_count"], 0)
                self.assertIn("LIST_STRUCTURE_UNRESOLVED", outline["issues"])
                result = eligibility(opportunity(record), {"enrollment": "enrolled"})
                self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
                self.assertFalse(result["requirements_complete"])
                predicates = leaves(result["rule"])
                self.assertIn(
                    {"kind": "work_study_status", "term": "2028-1", "value": state}, predicates
                )
                self.assertIn({"kind": "enrollment", "value": "leave"}, predicates)
                self.assertIn({"kind": "aid_bracket", "value": 6, "op": "lt"}, predicates)
                self.assertIn({"kind": "unparsed", "value": "교외 실습을 마친 학생"}, predicates)
                self.assertFalse(any("선발인원" in str(v) for v in predicates))
                for key, field in fields.items():
                    if key.startswith(PREFIX):
                        self.assertEqual(field.status, EvidenceStatus.PARTIAL)
                        self.assertIn(field.quote, text)

        for restricted in (
            body.replace("실습을 마친 학생 중", "실습 이수자 우대 학생 중"),
            body.replace("실습을 마친 학생 중", "실습을 마친 학생 또는 졸업한 학생 중"),
        ):
            predicates = leaves(json.loads(capture(restricted).evidence["required_rule"].value))
            self.assertNotIn("aid_bracket", {r["kind"] for r in predicates})
        self.assertNotIn(
            "work_study_status",
            {
                r["kind"]
                for r in leaves(
                    json.loads(
                        capture(body.replace("선발된", "선발 예정인"))
                        .evidence["required_rule"]
                        .value
                    )
                )
            },
        )

    def test_grade_heading_does_not_supply_missing_second_reference(self):
        template = "1. 지원자격\n가. 평점 기준: 누적 성적 3.4(백분위 86점) 이상 및 {}\n나. 재학생\n2. 신청방법\n온라인"
        for credits, period in [
            ("이수학점 12학점 이상", None),
            ("직전학기 취득학점 15학점 이상", "previous_term"),
        ]:
            with self.subTest(credits=credits):
                result = eligibility(opportunity(capture(template.format(credits))), {})
                predicates = leaves(result["rule"])
                self.assertIn(
                    {"kind": "gpa", "period": "cumulative", "value": "3.4", "op": "gte"}, predicates
                )
                self.assertNotIn("percentile", {r["kind"] for r in predicates})
                if period:
                    self.assertIn(
                        {"kind": "credits", "value": 15, "period": period, "op": "gte"}, predicates
                    )
                else:
                    self.assertIn({"kind": "unparsed", "value": credits}, predicates)
                self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
        unrelated = template.replace("평점 기준", "점수 기준").format("이수학점 16학점 이상")
        predicates = leaves(json.loads(capture(unrelated).evidence["required_rule"].value))
        self.assertNotIn("gpa", {r["kind"] for r in predicates})

    def test_substitute_term_is_gated_by_the_same_pending_assessment(self):
        primary = "가. 학자금 지원구간 3~7구간 (2028년 1학기)"
        note = (
            "※ 2028-1학기 학자금 지원구간 산정 중인 학생에 한하여 2027-2학기 학자금 지원구간을 인정"
        )
        body = f"1. 신청자격\n{primary}\n{note}\n나. 재학생\n2. 접수방법\n온라인"
        record = capture(body)
        row = next(
            v
            for k, v in record.evidence.items()
            if k.startswith(PREFIX) and v.quote == primary + "\n" + note
        )
        rule = json.loads(row.value)
        self.assertEqual(row.status, EvidenceStatus.PARTIAL)
        self.assertEqual(rule["operator"], "any")
        primary_rule, alternative = rule["conditions"]
        self.assertEqual(
            primary_rule,
            {"kind": "aid_bracket", "term": "2028-1", "op": "between", "value": [3, 7]},
        )
        self.assertEqual(
            alternative,
            {
                "operator": "all",
                "conditions": [
                    {"kind": "unparsed", "value": "2028-1학기 학자금 지원구간 산정 중"},
                    {**primary_rule, "term": "2027-2"},
                ],
            },
        )
        previous_only = {"financial_context": {"aid_bracket": {"term": "2027-2", "value": 5}}}
        self.assertEqual(
            eligibility(opportunity(record), previous_only)["decision"], "NEEDS_VERIFICATION"
        )
        for changed in (
            body.replace(note, note.replace("2028-1", "2027-1")),
            body.replace(note, note.replace("2027-2", "2028-2")),
            body.replace(note, note + " 단, 별도 심사 후 결정"),
            body.replace(note, "※ 공통 서류 추가\n" + note),
            body.replace(note, note.replace("지원구간을 인정", "지원구간 통지서를 제출")),
        ):
            with self.subTest(changed=changed):
                predicates = leaves(json.loads(capture(changed).evidence["required_rule"].value))
                self.assertEqual(
                    [v.get("term") for v in predicates if v["kind"] == "aid_bracket"], ["2028-1"]
                )
