import json
import unittest
from datetime import UTC, datetime

from chiron.eligibility import evaluate_rule
from chiron.matching import eligibility

URL = "https://example.edu/scholarships/15"
STATUS = {"kind": "enrollment", "value": "enrolled"}
LEAVE = {"kind": "enrollment", "value": "leave"}
BRACKET = {"kind": "aid_bracket", "value": 5, "op": "lte", "term": "2030-1"}
GPA = {"kind": "gpa", "value": 3, "period": "previous_term", "scale": 4.5, "op": "gte"}


def source(rule, *, complete=True):
    observation = {
        "url": URL,
        "source_id": "synthetic",
        "quote": "합성 지원 자격",
        "locator": "본문 > 자격",
        "status": "VERIFIED",
        "content_sha256": "e" * 64,
        "observed_at": datetime(2029, 10, 1, tzinfo=UTC).isoformat(),
    }
    return {
        "id": "synthetic",
        "title": "합성 모집",
        "official_url": URL,
        "requirements": [],
        "requirements_complete": complete,
        "evidence": {
            "title": observation | {"value": "합성 모집", "quote": "합성 모집"},
            "eligibility": observation | {"value": "합성 지원 자격"},
            "required_rule": observation | {"value": json.dumps(rule)},
        },
    }


class DecisionClarification(unittest.TestCase):
    def test_answered_alternative_is_pruned_even_when_another_clause_is_unknown(self):
        rule = {
            "operator": "all",
            "conditions": [{"operator": "any", "conditions": [STATUS, BRACKET]}, GPA],
        }
        notice = source(rule)
        assessed = eligibility(notice, {"enrollment": "enrolled"})
        (question,) = assessed["clarification"]["user_questions"]
        self.assertEqual(question["field"], "gpa.previous_term")
        self.assertEqual(question["condition_paths"], ["required.conditions[1]"])
        self.assertEqual(assessed["uncertainty_reasons"], ["USER_FACT_MISSING"])
        self.assertFalse(assessed["decision_trace"]["supplement"]["supplement_requested"])
        private = {"gpa": {"previous_term": {"value": "3.8731", "scale": 4.5}}}
        confirmed = eligibility(notice, {"enrollment": "enrolled", "financial_context": private})
        self.assertEqual(confirmed["decision"], "ELIGIBLE")
        self.assertEqual(confirmed["clarification"]["user_questions"], [])
        self.assertNotIn("3.8731", json.dumps(confirmed))
        compared = confirmed["decision_trace"]["compared_facts"]
        self.assertEqual([c["field"] for c in compared], ["enrollment", "gpa.previous_term"])

    def test_unknown_branches_share_one_question_and_known_negative_suppresses_questions(self):
        either = {"operator": "any", "conditions": [STATUS, LEAVE]}
        unknown = eligibility(source(either), {})
        (question,) = unknown["clarification"]["user_questions"]
        self.assertEqual(question["field"], "enrollment")
        self.assertEqual(
            question["condition_paths"], ["required.conditions[0]", "required.conditions[1]"]
        )
        blocked = eligibility(
            source({"operator": "all", "conditions": [BRACKET, STATUS]}),
            {"enrollment": "graduated"},
        )
        self.assertEqual(blocked["decision"], "INELIGIBLE")
        self.assertFalse(blocked["clarification"]["user_questions"])
        path = {"operator": "not", "conditions": [{"operator": "not", "conditions": [STATUS]}]}
        positive, checks = evaluate_rule(path, {"enrollment": "enrolled"})
        self.assertEqual(positive, "met")
        self.assertIs(checks[0]["under_negation"], False)

    def test_profile_and_source_gaps_are_separate_and_profile_values_stay_private(self):
        withheld = eligibility(source(BRACKET, complete=False), {})
        self.assertIn("USER_FACT_MISSING", withheld["uncertainty_reasons"])
        self.assertIn("SOURCE_INCOMPLETE", withheld["uncertainty_reasons"])
        self.assertFalse(withheld["clarification"]["user_questions"])
        missing_term = dict(BRACKET)
        del missing_term["term"]
        unresolved = eligibility(
            source(missing_term),
            {"financial_context": {"aid_bracket": {"term": "2029-2", "value": 2}}},
        )
        self.assertIn("TERM_UNSPECIFIED", unresolved["uncertainty_reasons"])
        self.assertFalse(unresolved["clarification"]["user_questions"])
        old_term = eligibility(
            source(BRACKET), {"financial_context": {"aid_bracket": {"term": "2029-2", "value": 2}}}
        )
        (question,) = old_term["clarification"]["user_questions"]
        self.assertIn("2030-1", question["question"])
        known = eligibility(
            source(GPA),
            {"financial_context": {"gpa": {"previous_term": {"value": 3.87, "scale": 4.3}}}},
        )
        self.assertIn("GPA_SCALES_DIFFER", known["uncertainty_reasons"])
        self.assertFalse(known["clarification"]["user_questions"])
        self.assertNotIn("3.87", json.dumps(known))

    def test_only_partial_exclusions_are_source_work_before_asking_for_income(self):
        row = source(BRACKET)
        fields = row["evidence"]
        fields["excluded_conditions"] = fields["eligibility"] | {
            "quote": "일부 예외 대상",
            "value": "일부 예외 대상",
            "status": "PARTIAL",
        }
        assessed = eligibility(row, {})
        self.assertEqual(assessed["decision"], "NEEDS_VERIFICATION")
        self.assertFalse(assessed["completeness"]["complete"])
        self.assertFalse(assessed["clarification"]["user_questions"])
        self.assertIn(
            "excluded_conditions", [c["field"] for c in assessed["clarification"]["source_checks"]]
        )
        either = source({"operator": "any", "conditions": [BRACKET, STATUS]})
        questions = eligibility(either, {})["clarification"]["user_questions"]
        self.assertEqual([q["field"] for q in questions], ["enrollment"])

    def test_source_actions_only_cite_the_relevant_observed_field(self):
        row = source(STATUS)
        fields = row["evidence"]
        fields["exception_conditions"] = fields["eligibility"] | {
            "value": "특정 조항 예외",
            "quote": "특정 조항 예외",
            "locator": "예외 1항",
        }
        fields["attachment_0"] = fields["eligibility"] | {
            "value": "https://example.edu/summary.pdf",
            "quote": "모집 첨부",
            "locator": "첨부 목록",
        }
        assessed = eligibility(row, {"enrollment": "enrolled"})
        checks = {x["code"]: x for x in assessed["clarification"]["source_checks"]}
        self.assertEqual(checks["EXCEPTION_UNRESOLVED"]["evidence"]["quote"], "특정 조항 예외")
        self.assertEqual(checks["ATTACHMENT_UNVERIFIED"]["evidence"]["locator"], "첨부 목록")
        absent = eligibility({"requirements": [], "evidence": {}}, {})
        (check,) = absent["clarification"]["source_checks"]
        self.assertIsNone(check["field"])
        self.assertEqual(check["evidence"], {})
