"""RC4 qualification harness only. These are new tests, separate from the frozen product suite."""

import copy
import unittest
from argparse import Namespace
from pathlib import Path

from benchmarks.scholarship import evaluate, rc4_gate, rc4_measures

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks" / "scholarship"
EVIDENCE = ROOT / "verification" / "rc4-quality" / "evaluation"


class Rc4Gate(unittest.TestCase):
    def setUp(self):
        self.data = evaluate.read(BENCH / "gate.synthetic.inputs.json")
        self.gold = evaluate.read(BENCH / "gate.synthetic.gold.json")
        self.pred = evaluate.read(EVIDENCE / "predictions" / "supplement" / "C.json")

    def test_matching_leaves_do_not_imply_the_right_scope_or_polarity(self):
        row = self.pred["records"]["gate-living"]["fields"]["required_rule"]
        tree = evaluate._comparable(row["value"])
        row["value"] = dict(tree, operator="all")
        changed = rc4_measures.score(self.pred, self.data, self.gold)
        self.assertEqual(changed["required_predicate_recall"]["value"], 1)
        self.assertEqual(changed["whole_tree_accuracy"]["value"], 0.5)
        row["value"] = {"operator": "not", "conditions": [tree]}
        negated = rc4_measures.score(self.pred, self.data, self.gold)
        self.assertEqual(negated["required_predicate_recall"]["numerator"], 1)

    def test_copied_text_and_wrong_locator_do_not_earn_source_credit(self):
        got = self.pred["records"]["gate-living"]["fields"]["eligibility"]
        got["locator"] = "text line 1"
        score = rc4_measures.score(self.pred, self.data, self.gold)
        self.assertEqual(score["literal_excerpt_coverage"]["numerator"], 2)
        self.assertEqual(score["source_locator_match"]["numerator"], 1)
        got["url"] = "https://example.edu/other-notice"
        score = rc4_measures.score(self.pred, self.data, self.gold)
        self.assertEqual(score["literal_excerpt_coverage"]["numerator"], 1)
        self.assertEqual(score["strict_excerpt_accuracy"]["numerator"], 2)

    def test_overclaim_and_missing_decisions_are_distinct(self):
        del self.pred["records"]["gate-labour"]["decisions"]["graduate"]
        self.pred["records"]["gate-conflict"]["decisions"]["student"] = "ELIGIBLE"
        rates = rc4_measures.score(self.pred, self.data, self.gold)
        self.assertEqual(rates["incorrect_eligible_rate"], rc4_measures.rate(1, 9))
        self.assertEqual(rates["missing_decisions"], rc4_measures.rate(1, 12))
        self.assertEqual(rates["decision_accuracy"], rc4_measures.rate(10, 12))
        self.assertIsNone(rc4_measures.rate(0, 0)["value"])

    def test_lock_rejects_a_short_independent_panel_and_a_mislabeled_product(self):
        with self.assertRaisesRegex(ValueError, "twenty"):
            rc4_gate.freeze(
                Namespace(input=BENCH / "gate.synthetic.inputs.json", partition="independent")
            )
        lock = evaluate.read(EVIDENCE / "supplement.lock.json")
        with self.assertRaisesRegex(ValueError, "locked engine"):
            rc4_gate.verify_arm("A", lock, self.pred)
        forged = copy.deepcopy(self.pred)
        forged["model_recording"]["provenance"] = "synthetic_response"
        with self.assertRaisesRegex(ValueError, "actual model"):
            rc4_gate.verify_arm("C", lock, forged)

    def test_preserved_predictions_match_each_receipt_and_reference_classes(self):
        for panel in ("previous", "supplement"):
            data = evaluate.read(EVIDENCE / f"{panel}.comparison.json")
            self.assertEqual(evaluate.sha(EVIDENCE / f"{panel}.lock.json"), data["lock_sha256"])
            for arm, result in data["arms"].items():
                raw = EVIDENCE / "predictions" / panel / f"{arm}.json"
                self.assertEqual(evaluate.sha(raw), result["prediction_sha256"])
        inputs = self.data
        inputs["cases"][-1]["attachments"].append(
            copy.deepcopy(inputs["cases"][-1]["attachments"][0])
        )
        with self.assertRaisesRegex(ValueError, "unique"):
            rc4_gate.cohort(inputs)
