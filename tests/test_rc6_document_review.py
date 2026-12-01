"""Public proposals reuse the issuer's list logic and bind every reviewed leaf."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from chiron.collectors.extraction import extract_detail
from chiron.core import ChironError, Health, Record, Scan, Source
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
from chiron.matching import eligibility
from chiron.service import Chiron

BODY = """지원 자격: 다음 중 하나를 충족하는 사람
① 재학생
② 휴학 중인 사람
신청 기간: 2026.12.1. ~ 2026.12.20."""


class DocumentProposal(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.store = Chiron(self.path).public
        url = "https://example.edu/notice/19"
        self.record = Record("19", url, "합성 생활비 사업", ("scholarship",), url)
        self.source = Source("dev:nodes", "합성 대학", "external", url, "fixture", official=True)
        self.notice = self.capture(BODY)
        self.task = extraction_task(self.notice)
        self.proposal = {
            "schema": PROPOSAL,
            **{k: self.task[k] for k in ("notice_id", "official_url", "task_sha256")},
            "claims": [
                {k: s[k] for k in ("segment_id", "locator", "quote", "role", "program")}
                | {"rule": {"kind": "enrollment", "value": state}}
                for s, state in zip(self.task["segments"], ("enrolled", "leave"), strict=True)
            ],
        }

    def capture(self, body, day=1):
        record = extract_detail(
            self.record,
            self.record.title + "\n" + body,
            source=self.source,
            content_type="text/plain",
        ).record
        self.store.apply(
            [
                Scan(
                    self.source,
                    Health.WORKING,
                    f"2026-12-{day:02d}T01:00:00Z",
                    (record,),
                    listing_parsed=True,
                    mode="fixture",
                )
            ]
        )
        return self.store.get(self.record.key)

    def test_closed_or_review_survives_restart_and_is_invalidated_by_new_document(self):
        before = eligibility(self.notice, {"enrollment": "leave"})
        self.assertEqual(before["decision"], "NEEDS_VERIFICATION")
        self.assertEqual(self.task["route"], "SEMANTIC_REVIEW_REQUIRED")
        self.proposal["claims"].reverse()
        review = review_proposal(self.notice, self.proposal)
        self.assertTrue(review["requirements_complete"])
        self.assertEqual(review["required_rule"]["operator"], "any")
        self.assertEqual(review["model_calls"], 0)
        self.store.apply_eligibility_proposal(self.record.key, self.proposal)
        read_again = Chiron(self.path).public.get(self.record.key)
        self.assertEqual(eligibility(read_again, {"enrollment": "leave"})["decision"], "ELIGIBLE")
        stored = read_again["evidence"]["required_rule"]
        self.assertEqual(stored["method"], "reviewed-document-nodes")
        self.assertEqual(len({r["locator"] for r in stored["citations"]}), 3)
        self.assertEqual([r["quote"] for r in stored["citations"]], BODY.splitlines()[:3])
        reread_task = extraction_task(read_again)
        self.assertEqual(reread_task["route"], "RULE_SUFFICIENT")
        self.assertEqual(reread_task["task_sha256"], self.task["task_sha256"])
        changed = self.capture(BODY.replace("휴학 중인 사람", "졸업생"), 2)
        self.assertNotIn("supplement_review", changed.get("notice_analysis", {}))
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            self.store.apply_eligibility_proposal(self.record.key, self.proposal)
        self.assertFalse((self.path / "private.sqlite3").exists())

    def test_incomplete_forged_or_cross_scope_proposals_cannot_be_saved(self):
        incomplete = copy.deepcopy(self.proposal)
        incomplete["claims"].pop()
        self.assertIsNone(review_proposal(self.notice, incomplete)["required_rule"])
        for key, value in (
            ("program", "다른 유형"),
            ("quote", "졸업생"),
            ("locator", self.proposal["claims"][0]["locator"]),
        ):
            proposal = copy.deepcopy(self.proposal)
            proposal["claims"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ChironError):
                review_proposal(self.notice, proposal)
        wrong = copy.deepcopy(self.proposal)
        wrong["claims"][1]["rule"]["value"] = "graduated"
        self.assertEqual(review_proposal(self.notice, wrong)["status"], "CONFLICTING_EVIDENCE")
        wrong["claims"][1]["rule"] = {
            "operator": "any",
            "conditions": [
                {"kind": "enrollment", "value": "leave"},
                {"kind": "enrollment", "value": "graduated"},
            ],
        }
        with self.assertRaises(ChironError):
            self.store.apply_eligibility_proposal(self.record.key, wrong)

    def test_each_stored_operand_reference_is_rechecked_before_reuse(self):
        self.store.apply_eligibility_proposal(self.record.key, self.proposal)
        current = self.store.get(self.record.key)["evidence"]["required_rule"]
        current["citations"][2]["locator"] = current["citations"][1]["locator"]
        with self.store.db.transaction(write=True) as db:
            db.execute(
                "UPDATE eligibility_supplements SET evidence=? WHERE opportunity_id=?",
                (json.dumps(current), self.record.key),
            )
        reopened = self.store.get(self.record.key)
        self.assertNotIn("supplement_review", reopened.get("notice_analysis", {}))
        self.assertEqual(
            eligibility(reopened, {"enrollment": "leave"})["decision"], "NEEDS_VERIFICATION"
        )

    def test_missing_official_structure_suppresses_new_proposals_and_old_excerpt_review(self):
        notice = copy.deepcopy(self.notice)
        notice["evidence"]["requirements_review_structure"] = notice["evidence"]["title"] | {
            "value": "LIST_STRUCTURE_UNRESOLVED",
            "status": "PARTIAL",
            "method": "detail-scope-review",
        }
        task = extraction_task(notice)
        self.assertEqual(task["route"], "DOCUMENT_STRUCTURE_REQUIRED")
        self.assertIn("LIST_STRUCTURE_UNRESOLVED", task["blockers"])
        self.assertFalse(task["supplement_requested"])
        with self.assertRaisesRegex(ChironError, "Regenerate"):
            review_proposal(notice, self.proposal)
        new_proposal = self.proposal | {"task_sha256": task["task_sha256"]}
        self.assertIsNone(review_proposal(notice, new_proposal)["required_rule"])

    def test_task_budget_is_versioned_and_profile_is_never_sent(self):
        notice = self.notice | {"profile": {"private_value": "PRIVATE_SENTINEL"}}
        public_task = extraction_task(notice)
        self.assertNotIn("PRIVATE_SENTINEL", json.dumps(public_task))
        repeated = extraction_task(notice, attempted_task_sha256=self.task["task_sha256"])
        self.assertEqual(repeated["task_sha256"], self.task["task_sha256"])
        self.assertFalse(repeated["supplement_requested"])
        self.assertEqual(repeated["review_budget"]["remaining"], 0)
        self.assertEqual(
            extraction_task(notice, attempted_task_sha256="f" * 64)["review_budget"]["remaining"], 1
        )
        with self.assertRaises(ChironError):
            extraction_task(notice, attempted_task_sha256="invalid")
