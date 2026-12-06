import unittest

from scripts.research_tuning import aggregate, score_case
from scripts.score_semantic_review import score

A = {"kind": "enrollment", "value": "enrolled"}
B = {"kind": "citizenship", "value": "KR"}
TREE = {"operator": "any", "conditions": [A, {"operator": "all", "conditions": [A, B]}]}


class SemanticScoringTests(unittest.TestCase):
    def setUp(self):
        case = {
            "expression": TREE,
            "applicant_group": "일반",
            "exceptions": [],
            "decisions": {"private-profile": "INELIGIBLE"},
        }
        self.gold = {
            "partition": "tuning",
            "inputs_sha256": "a" * 64,
            "records": {"one": case, "two": case | {"expression": B}},
        }
        ref = {"id": "one", "section_heading": 1, "anchor": 2, "ranges": [[2, 3]]}
        self.reference = {
            "schema": "chiron.tuning-section-reference/1",
            "inputs_sha256": "a" * 64,
            "notices": [ref, ref | {"id": "two", "section_heading": 2}],
        }
        self.output = {"applicant_group": "일반", "atoms": [A, A, B], "selected": [1, 2, 3, 3, 4]}

    def test_occurrences_missing_and_no_implicit_tree(self):
        result = score(self.gold, {"one": self.output}, self.reference)
        self.assertEqual(result["missing_notices"], 1)
        self.assertNotIn("private-profile", str(result))
        m = result["metrics"]
        self.assertEqual(m["local_atom_precision"]["micro"]["denominator"], 2)
        self.assertEqual(m["local_atom_recall"]["micro"]["rate"], 0.5)
        self.assertEqual(m["local_atom_recall"]["macro_rate"], 0.3333)
        self.assertEqual(m["local_atom_precision"]["macro_defined_notices"], 1)
        self.assertIsNone(m["condition_precision"]["micro"]["rate"])
        self.assertEqual(m["condition_recall"]["micro"]["rate"], 0)
        self.assertEqual(m["exact_tree"]["micro"]["rate"], 0)
        self.assertEqual(m["eligibility_missing"]["micro"]["numerator"], 2)
        self.assertEqual(m["anchor_recall"]["micro"]["rate"], 0.5)
        self.assertEqual(m["outside_lines"]["micro"]["numerator"], 1)

    def test_groups_headings_and_original_metrics(self):
        wrong = self.output | {"applicant_group": "다른 유형", "expression": TREE}
        predictions = {"one": wrong, "two": self.output | {"selected": [2], "expression": B}}
        m = score(self.gold, predictions, self.reference)["metrics"]
        self.assertEqual(m["local_atom_recall"]["micro"]["numerator"], 1)
        self.assertEqual(m["evidence_line_precision"]["micro"]["rate"], 0.75)
        self.assertEqual(m["evidence_line_precision"]["macro_rate"], 0.8333)
        self.assertEqual(m["anchor_recall"]["micro"]["rate"], 1)
        existing = aggregate(
            [score_case(v, predictions[k]) for k, v in self.gold["records"].items()]
        )
        self.assertEqual({k: m[k] for k in existing}, existing)

    def test_reject_unregistered_inputs_and_invalid_leaves(self):
        with self.assertRaises(ValueError):
            score(self.gold | {"partition": "independent"}, {}, self.reference)
        with self.assertRaises(ValueError):
            score(self.gold, {}, self.reference | {"inputs_sha256": "b" * 64})
        with self.assertRaises(ValueError):
            score(self.gold, {"unknown": {}}, self.reference)
        with self.assertRaises(ValueError):
            score(self.gold, {}, self.reference | {"notices": self.reference["notices"] * 2})
        for output in ({"atoms": [TREE]}, {"selected": [True]}, {"selected": [0]}):
            with self.assertRaises(ValueError):
                score(self.gold, {"one": output}, self.reference)
