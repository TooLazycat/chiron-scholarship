"""Evidence quality and raw model predictions are measured against source-bound synthetic units."""

import copy
import hashlib
import unittest
from pathlib import Path

from benchmarks.scholarship import evaluate, rc6_study

PANEL = Path(__file__).resolve().parents[1] / "verification/v030rc6/experiment"


class DocumentStudyTests(unittest.TestCase):
    def test_pinned_public_packet_and_reference_files(self):
        freeze = evaluate.read(PANEL / "freeze.json")
        for name, value in freeze["files"].items():
            self.assertEqual(evaluate.sha(PANEL / name), value)
        receipt = evaluate.read(PANEL / "neutral.batch.json")
        for tag, filename in (
            ("input", "development.inputs.json"),
            ("prompt", "neutral-prompt.md"),
            ("packet", "neutral.request.json"),
            ("response", "neutral.response.json"),
        ):
            self.assertEqual(receipt[tag + "_sha256"], evaluate.sha(PANEL / filename))
        inputs = evaluate.read(PANEL / "development.inputs.json")
        model = evaluate.read(PANEL / "neutral.response.json")
        self.assertEqual(set(model), {doc["id"] for doc in inputs["cases"]})
        for doc in inputs["cases"]:
            self.assertEqual(doc["official_url"], model[doc["id"]]["official_url"])

    def test_bound_request_and_proposal_projections(self):
        req = evaluate.read(PANEL / "hybrid.request.json")
        resp = evaluate.read(PANEL / "hybrid.response.json")
        receipt = evaluate.read(PANEL / "hybrid.batch.json")
        review = evaluate.read(PANEL / "claim-adjudication.json")
        self.assertEqual(set(req), set(resp))
        self.assertEqual(receipt["response_sha256"], review["response_sha256"])
        self.assertEqual(receipt["request_sha256"], evaluate.sha(PANEL / "hybrid.request.json"))
        self.assertEqual(receipt["response_sha256"], evaluate.sha(PANEL / "hybrid.response.json"))
        self.assertEqual(receipt["prompt_sha256"], evaluate.sha(PANEL / "proposal-prompt.md"))
        for key, proposal in resp.items():
            packet = req[key]
            self.assertEqual(proposal["task_sha256"], packet["task"]["task_sha256"])
            self.assertEqual(set(packet), {"notice", "task"})
            self.assertNotIn("synthetic_profiles", packet["notice"])
        for prefix, name in (("old", "original.proposals.json"), ("new", "proposals.json")):
            self.assertEqual(
                evaluate.read(PANEL / name),
                {key.split(":")[1]: p for key, p in resp.items() if key.startswith(prefix + ":")},
            )

    def test_segment_offsets_require_source_digest_and_true_source_span(self):
        text = "재학생 또는 휴학생"
        case = {
            "body": text,
            "official_url": "https://example.org/notice",
            "content_type": "text/plain",
        }
        leaf = {"kind": "enrollment", "value": "leave"}
        node = {
            "op": "predicate",
            "url": case["official_url"],
            "locator": "text line 1, block 1, chars 7:10",
            "quote": "휴학생",
            "content_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "path": "required",
            "value": leaf,
        }
        self.assertEqual(len(text), 10)
        candidates = rc6_study.evidence_anchors(case, {"nodes": [node]}, leaf)
        self.assertEqual((candidates[0].get("start"), candidates[0].get("end")), (7, 10))
        for change in (
            {"url": "https://example.org/different"},
            {"content_sha256": "0" * 64},
            {"quote": "재학생"},
        ):
            with self.subTest(change=change):
                result = rc6_study.evidence_anchors(case, {"nodes": [node | change]}, leaf)
                self.assertNotIn("start", result[0])

    def test_operator_polarity_and_positions_do_not_get_credit_from_raw_leaf_overlap(self):
        case = {"id": "x", "official_url": "https://example.org/notice", "body": "재학생 휴학생"}
        tree = {
            "operator": "any",
            "conditions": [
                {"kind": "enrollment", "value": "enrolled"},
                {"kind": "enrollment", "value": "leave"},
            ],
        }
        whole = {
            "document": "body",
            "start": 0,
            "end": 3,
            "quote": "재학생",
            "node": tree["conditions"][0],
        }
        labels = {
            "cases": [
                {
                    "id": "x",
                    "decisions": {"a": "ELIGIBLE", "b": "INELIGIBLE", "c": "NEEDS_VERIFICATION"},
                }
            ]
        }
        annotations = {
            "cases": {
                "x": {"closed": True, "tree": tree, "review_reference": "local", "anchors": [whole]}
            }
        }
        row = {
            "tree": copy.deepcopy(tree),
            "closed": True,
            "anchors": [whole | {"start": 4, "end": 7}],
            "decisions": {"a": "INELIGIBLE", "b": "ELIGIBLE", "c": "ELIGIBLE"},
        }
        row["tree"]["operator"] = "all"
        scores = rc6_study.score({"cases": [case]}, labels, annotations, {"x": row})
        for name, pair in (
            ("leaf_recall", (2, 2)),
            ("logical_scope_accuracy", (0, 1)),
            ("tree_accuracy", (0, 1)),
            ("node_location_recall", (0, 1)),
            ("false_eligible", (2, 2)),
            ("false_ineligible", (1, 2)),
        ):
            self.assertEqual((scores[name]["numerator"], scores[name]["denominator"]), pair)
