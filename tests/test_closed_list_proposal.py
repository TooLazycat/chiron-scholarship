"""A host may express equivalent logic, but cannot change the publisher's scope."""

import copy
import json

from chiron.collectors.extraction import extract_detail
from chiron.core import ChironError
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
from chiron.matching import eligibility
from chiron.proposal_scope import WITNESS
from chiron.reviewed_nodes import equivalent_meaning

from .support import WorkspaceTest, notice, scan, source

FIRST = {"kind": "enrollment", "value": "enrolled"}
SECOND = {"kind": "enrollment", "value": "leave"}
CHOICE = {"operator": "any", "conditions": [FIRST, SECOND]}
CLOSURE = "추가 지원 요건이나 제외 사항은 없습니다."


def negate(node):
    return {"operator": "not", "conditions": [node]}


class ClosedListProposalTests(WorkspaceTest):
    def capture(self, closure=CLOSURE, extra=""):
        record = notice(title="지원 공고")
        body = (
            f"<article><h1>{record.title}</h1><section><h2>지원 자격</h2>"
            "<p>다음 중 하나 이상을 충족해야 합니다.</p><ol><li>재학생</li><li>휴학생</li></ol>"
            f"<p>{closure}</p>{extra}</section></article>"
        )
        seen = extract_detail(record, body, source=source()).record
        self.store.apply([scan(seen)])
        return self.store.get(record.key)

    def proposal(self, row, rule):
        task = extraction_task(row)
        return {
            "schema": PROPOSAL,
            **{key: task[key] for key in ("notice_id", "official_url", "task_sha256")},
            "claims": [
                {key: span[key] for key in ("segment_id", "role", "program", "locator", "quote")}
                | {"rule": rule}
                for span in task["segments"]
            ],
        }

    def test_equivalent_expression_with_all_unknown_and_operator_scope(self):
        row = self.capture()
        alternative = negate({"operator": "all", "conditions": [negate(FIRST), negate(SECOND)]})
        proposal = self.proposal(row, alternative)
        review = review_proposal(row, proposal)
        self.assertTrue(review["requirements_complete"])
        self.assertEqual(len(review["decision_trace"]["list_scope_proof"]["item_locators"]), 2)
        self.store.apply_eligibility_proposal(row["id"], proposal)
        saved = self.store.get(row["id"])
        for status, expected in (
            ("enrolled", "ELIGIBLE"),
            ("graduated", "INELIGIBLE"),
            (None, "NEEDS_VERIFICATION"),
        ):
            profile = {"enrollment": status} if status else {}
            self.assertEqual(eligibility(saved, profile)["decision"], expected)
        for bad in (FIRST, negate(CHOICE), {"operator": "all", "conditions": [FIRST, SECOND]}):
            self.assertEqual(
                review_proposal(row, self.proposal(row, bad))["status"], "CONFLICTING_EVIDENCE"
            )

    def test_unsupported_scope_never_certifies_a_host_answer(self):
        row = self.capture(extra="<p>단, 휴학생은 지역 요건을 별도로 확인해야 합니다.</p>")
        self.assertNotIn(WITNESS, row["evidence"])
        self.assertFalse(review_proposal(row, self.proposal(row, CHOICE))["requirements_complete"])
        self.assertFalse(row["requirements_complete"])

    def test_witness_identity_and_corrupted_segment_boundaries(self):
        row = self.capture()
        self.store.apply_eligibility_proposal(row["id"], self.proposal(row, CHOICE))
        stored = self.store.get(row["id"])["evidence"]["required_rule"]
        stored["witness_sha256"] = "0" * 64
        with self.store.db.transaction(write=True) as conn:
            conn.execute(
                "UPDATE eligibility_supplements SET evidence=? WHERE opportunity_id=?",
                (json.dumps(stored), row["id"]),
            )
        reread = self.store.get(row["id"])
        self.assertNotIn("supplement_review", reread.get("notice_analysis", {}))
        broken = copy.deepcopy(row)
        broken["evidence"][WITNESS]["value"] = "[[123]]"
        self.assertFalse(
            review_proposal(broken, self.proposal(broken, CHOICE))["requirements_complete"]
        )

    def test_model_cannot_edit_issued_span(self):
        row = self.capture()
        proposed = self.proposal(row, CHOICE)
        proposed["claims"][0]["quote"] += " 졸업생"
        with self.assertRaises(ChironError):
            self.store.apply_eligibility_proposal(row["id"], proposed)

    def test_boolean_tautology_does_not_remove_missing_fact(self):
        # Absorption of an unknown operand is acceptable only under three-valued semantics.
        left = {
            "operator": "all",
            "conditions": [FIRST, {"operator": "any", "conditions": [SECOND, negate(SECOND)]}],
        }
        right = {
            "operator": "any",
            "conditions": [FIRST, {"operator": "all", "conditions": [FIRST, SECOND]}],
        }
        self.assertIs(equivalent_meaning(left, right), False)
