import unittest

from benchmarks.evaluation.corpus import date_key, ratio, reference, score, specimens


class DeadlineBenchmarkTests(unittest.TestCase):
    def test_fixed_denominator_and_non_applicability_are_independent(self):
        reference_values = {
            "timed": {"kind": "datetime", "expected": "2026-12-12T00:00:00+09:00"},
            "untimed": {"kind": "date", "expected": "2026-12-12"},
            "conditional": {"kind": "conditional", "expected": None},
            "multiple": {"kind": "multiple", "expected": None},
        }
        date_prediction = {"value": "2026-12-12", "precision": "date", "status": "VERIFIED"}
        empty = {"value": None}
        predictions = {
            "timed": date_prediction,
            "untimed": empty,
            "conditional": date_prediction,
            "multiple": date_prediction | {"status": "CONFLICT"},
        }
        metrics, errors = score(predictions, reference_values)
        self.assertEqual(metrics["correct_among_supplied_for_applicable"], ratio(0, 1))
        self.assertEqual(metrics["provided_among_applicable"], ratio(1, 2))
        self.assertEqual(metrics["incorrect_single_on_nonfixed"], ratio(1, 2))
        self.assertEqual(metrics["correct_among_all_single_deadline_claims"], ratio(0, 2))
        self.assertEqual(set(errors), {"timed", "untimed", "conditional"})

    def test_same_exact_deadline_in_kst_and_utc(self):
        korean = date_key("2026-12-04T14:00:00+09:00", "datetime")
        self.assertEqual(korean, date_key("2026-12-04T05:00:00+00:00", "datetime"))
        self.assertNotEqual(korean, date_key("2026-12-04", "date"))
        with self.assertRaises(ValueError):
            date_key("2026-12-04T14:00:00", "datetime")

    def test_missing_predictions_cannot_quietly_leave_the_denominator(self):
        with self.assertRaisesRegex(ValueError, "IDs differ"):
            score({}, {"untested": {"kind": "date", "expected": "2026-12-12"}})
        self.assertIsNone(ratio(0, 0)["percent"])

    def test_disjoint_frozen_panels_and_applicable_gold(self):
        panels = {name: reference(name) for name in ("initial", "confirmation", "fieldwork")}
        all_ids = [row_id for values in panels.values() for row_id in values]
        self.assertEqual(len(all_ids), len(set(all_ids)))
        for panel, gold in panels.items():
            examples = specimens(panel)
            self.assertEqual({case.id for case in examples}, gold.keys())
            self.assertEqual(len(examples), len(gold))
            for row in gold.values():
                if row["kind"] in {"date", "datetime"}:
                    self.assertIsNotNone(date_key(row["expected"], row["kind"]))
                else:
                    self.assertIsNone(row["expected"])
