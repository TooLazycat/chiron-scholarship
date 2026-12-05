import unittest

from scripts import research_metrics as scorer


class ResearchMetricsTests(unittest.TestCase):
    def test_missing_conditional_and_unequal_notice_weights(self):
        first = scorer.readiness_counts({"a": "CONDITIONAL"}, {})
        second = scorer.readiness_counts(
            {k: "CONDITIONAL" for k in "abc"}, {k: "CONDITIONAL" for k in "abc"}
        )
        absent = scorer.readiness_counts({"a": "NEEDS_VERIFICATION"}, {"a": "NEEDS_VERIFICATION"})
        stats = scorer.aggregate([first, second, absent])
        self.assertEqual(first["readiness_missing"], (1, 1))
        self.assertEqual(first["readiness_abstention"], (0, 1))
        self.assertEqual(stats["conditional_recall"]["micro"]["rate"], 0.75)
        self.assertEqual(stats["conditional_recall"]["macro_rate"], 0.5)
        self.assertEqual(stats["conditional_recall"]["macro_defined_notices"], 2)
        self.assertIsNone(scorer.aggregate([absent])["conditional_precision"]["macro_rate"])

    def test_expired_and_uncertain_deadline(self):
        pred = {"sample": "CONDITIONAL"}
        actual = {"sample": "NEEDS_VERIFICATION"}
        self.assertNotIn(
            "conditional_precision", scorer.readiness_counts(actual, pred, expired=True)
        )
        self.assertEqual(
            scorer.readiness_counts(actual, pred, deadline_time_unknown=True)[
                "conditional_precision"
            ],
            (0, 1),
        )
        with self.assertRaises(ValueError):
            scorer.readiness_counts(pred, pred, deadline_time_unknown=True)

    def test_actual_negatives_and_schema(self):
        stats = scorer.decision_counts(
            {"a": "ELIGIBLE", "b": "NEEDS_VERIFICATION", "c": "INELIGIBLE"},
            {"b": "INELIGIBLE", "c": "ELIGIBLE"},
        )
        self.assertEqual(stats["false_ineligible"], (1, 2))
        self.assertEqual(stats["false_eligible"], (1, 2))
        self.assertEqual(stats["eligible_recall"], (0, 1))
        with self.assertRaises(ValueError):
            scorer.decision_counts({}, {"extra": "ELIGIBLE"})
        with self.assertRaises(ValueError):
            scorer.unique_keys([("a", 1), ("a", 2)])

    def test_or_binding_scope_and_order(self):
        def branch(op, *nodes):
            return {"operator": op, "conditions": list(nodes)}

        a, b, c, d = ({"kind": "institution_name", "value": v} for v in "abcd")
        first = branch("all", branch("any", a, b), branch("any", c, d))
        switched = branch("all", branch("any", a, c), branch("any", b, d))
        reordered = branch("all", branch("any", d, c), branch("any", b, a))
        self.assertEqual(scorer.bound_rule(first), scorer.bound_rule(reordered))
        self.assertNotEqual(scorer.bound_rule(first), scorer.bound_rule(switched))
        self.assertNotEqual(
            scorer.bound_rule(first), scorer.bound_rule(first | {"applicant_scope": "transfer"})
        )

    def test_evidence_requires_current_bound_slot(self):
        base = {
            "quote": "현재 차수 수료 확인",
            "locator": "본문 2항",
            "source_revision_sha256": "a" * 64,
            "evidence_level": "document",
        }
        slots = {k: [base] for k in "abcd"}
        pred = {
            "a": base,
            "b": base | {"evidence_level": "self_declared"},
            "c": base | {"source_revision_sha256": "b" * 64},
        }
        self.assertEqual(scorer.evidence_counts(slots, pred)["evidence_completeness"], (1, 4))
        for invalid in (
            {"source_revision_sha256": "x"},
            {"source_revision_sha256": "g" * 64},
            {"source_revision_sha256": 1},
            {"quote": " \t"},
            {"locator": "\n"},
        ):
            record = base | invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                scorer.evidence_counts({"slot": [record]}, {"slot": record})
