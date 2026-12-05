import json
import unittest
from hashlib import sha256
from pathlib import Path

from chiron.matching import eligibility
from chiron.section_requirements import PREFIX

from .test_scoped_section_requirements import capture, opportunity

STUDY = Path(__file__).resolve().parents[1] / "verification/copilot-040/real-eligibility"


def leaves(rule):
    if "operator" in rule:
        return [leaf for child in rule["conditions"] for leaf in leaves(child)]
    return [rule]


class AlphaSections(unittest.TestCase):
    def test_frozen_scope_cases(self):
        raw = (STUDY / "alpha-sections/contrast.json").read_bytes()
        self.assertEqual(
            sha256(raw).hexdigest(),
            "cd838ad3240a7faa307bc992dcc8d68a5398dc0a61329036518bffc0f35513ad",
        )
        data = json.loads(raw)
        for case in data["cases"]:
            with self.subTest(case=case["id"]):
                row = capture(case["body"])
                verdict = eligibility(opportunity(row), data["profile"])
                rules = leaves(verdict.get("rule") or {})
                self.assertLessEqual(set(case.get("expect", [])), {r.get("kind") for r in rules})
                if case.get("abstain"):
                    self.assertEqual(verdict["decision"], "NEEDS_VERIFICATION")
                if case["id"] == "school-stage":
                    self.assertEqual(
                        next(r for r in rules if r["kind"] == "aid_bracket")["term"], "2025-1"
                    )
                    self.assertFalse(any(r.get("value") == 17 for r in rules))
                    self.assertTrue(
                        all(
                            field.quote in case["body"]
                            for k, field in row.evidence.items()
                            if k.startswith(PREFIX)
                        )
                    )
                if case["id"] == "other-term":
                    self.assertEqual(
                        next(r for r in rules if r["kind"] == "credits")["period"], "cumulative"
                    )

    def test_frozen_career_transfer_with_positive_and_negative_credit_clauses(self):
        study = STUDY / "necessary-study"
        inputs = json.loads((study / "contrast-inputs.json").read_bytes())
        labels = json.loads((study / "contrast-labels.json").read_bytes())["decisions"]
        for case in inputs["cases"]:
            row = opportunity(capture(case["body"], case["title"]))
            for pid, profile in inputs["synthetic_profiles"].items():
                with self.subTest(case=case["id"], profile=pid):
                    result = eligibility(row, profile)
                    self.assertEqual(result["decision"], labels[case["id"]][pid])
                    if result["decision"] == "INELIGIBLE":
                        self.assertTrue(result["rule_source_field"].startswith(PREFIX))
                        self.assertIn(result["evidence"]["quote"], case["body"])

    def test_parenthetical_score_never_supplies_gpa_scale_or_aid_term(self):
        heading = "1. 신청자격: 아래 두 가지 조건을 모두 충족하는 학부 재학생"
        grade = "학자금 지원구간 6구간 이내이며, 누적 평점평균이 3.2(백분위 85점) 이상인 재학생"
        row = capture(f"{heading}\n가. {grade}\n나. 추천서 제출 필수\n2. 신청방법\n온라인")
        result = eligibility(opportunity(row), {})
        rules = leaves(result["rule"])
        self.assertEqual(
            [r for r in rules if r["kind"] == "gpa"],
            [{"kind": "gpa", "period": "cumulative", "value": "3.2", "op": "gte"}],
        )
        self.assertNotIn("term", next(r for r in rules if r["kind"] == "aid_bracket"))
        self.assertNotIn("percentile", [r["kind"] for r in rules])
        self.assertEqual([r["kind"] for r in rules].count("enrollment"), 1)
        self.assertEqual(result["decision"], "NEEDS_VERIFICATION")
