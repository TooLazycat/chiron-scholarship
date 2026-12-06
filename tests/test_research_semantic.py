from pathlib import Path
from unittest import TestCase

from chiron.semantic_review import host_task
from scripts.research_semantic import evaluate, predict_one

from .test_semantic_review import ENROLLED, answer, packet


class OfflineReplay(TestCase):
    def test_contradictory_host_and_missing_attachment_are_read_only(self):
        case, _ = packet("지원 자격\n재학생")
        case["source"]["id"] = "example"
        case["attachments"] = [{"status": "missing", "reason": "not captured"}]
        panel = {"one": {"fields": {}, "observed_at": case["as_of"]}}
        lines = {
            "invalid": 0,
            "body_sha256": case["body_sha256"],
            "id": case["id"],
            "selected": [3],
            "review": True,
        }
        raw = answer(case, ENROLLED, tree=["not", 2, 0])
        arms, audit = predict_one(case, panel, raw, lines)
        self.assertEqual(audit["local_checks"], {"unknown": 1})
        self.assertEqual(audit["blockers"], ["ATTACHMENT_SCOPE_UNRESOLVED"])
        self.assertEqual(arms["hybrid"]["atoms"], [ENROLLED])
        self.assertEqual({v["decisions"]["one"] for v in arms.values()}, {"NEEDS_VERIFICATION"})
        self.assertTrue(all(r["expression"] is None for r in arms.values()))
        self.assertNotEqual(
            host_task(case)["task_sha256"], host_task(case | {"attachments": []})["task_sha256"]
        )

    def test_changed_decision_aborts_before_labels(self):
        outputs = {
            m: {"example": {"decisions": {"a": decision}}}
            for m, decision in (
                ("host", "INELIGIBLE"),
                ("rules", "NEEDS_VERIFICATION"),
                ("hybrid", "NEEDS_VERIFICATION"),
            )
        }
        with self.assertRaisesRegex(ValueError, "기본 정책"):
            evaluate(
                Path("unavailable"),
                {},
                {"outputs": outputs, "audit": {"example": {}}},
                [{"id": "example"}],
                {"example": {"a": {}}},
            )
