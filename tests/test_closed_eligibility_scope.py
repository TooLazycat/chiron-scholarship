import copy

from chiron.collectors.extraction import extract_detail
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
from chiron.matching import eligibility
from chiron.proposal_scope import REVISION_WITNESS, verify_revision_scope
from chiron.reviewed_nodes import equivalent_meaning

from .support import WorkspaceTest, notice, scan, source


class ClosedScopeTests(WorkspaceTest):
    def capture(self, text):
        record = notice(title="학적 변경 안내")
        doc = extract_detail(
            record, record.title + "\n" + text, content_type="text/plain", source=source()
        )
        self.store.apply([scan(doc.record)])
        return self.store.get(record.key)

    @staticmethod
    def propose(row, value):
        task = extraction_task(row)
        return {
            "schema": PROPOSAL,
            **{k: task[k] for k in ("notice_id", "official_url", "task_sha256")},
            "claims": [
                {k: segment[k] for k in ("segment_id", "role", "program", "locator", "quote")}
                | {"rule": {"kind": "enrollment", "value": value}}
                for segment in task["segments"]
            ],
        }

    def test_revision_rechecks_full_scope_after_storage_and_on_source_change(self):
        text = (
            "신청 요건(구 공고): 졸업생\n최종 정정 사항: 종전 학적 요건을 폐지하고 휴학생만 허용합니다. "
            "정정 기준은 이 공고 전체에 적용되며 별도 요건은 없습니다."
        )
        row = self.capture(text)
        self.assertIn(REVISION_WITNESS, row["evidence"])
        proposal = self.propose(row, "leave")
        wrong = review_proposal(row, self.propose(row, "graduated"))
        self.assertEqual(wrong["status"], "CONFLICTING_EVIDENCE")
        self.store.apply_eligibility_proposal(row["id"], proposal)
        self.assertEqual(
            eligibility(self.store.get(row["id"]), {"enrollment": "leave"})["decision"], "ELIGIBLE"
        )
        for change in (
            {"content_sha256": "0" * 64},
            {"locator": "another line"},
            {"value": "[[10], [5]]"},
            {"quote": "unrelated text"},
        ):
            fields = copy.deepcopy(row["evidence"])
            fields[REVISION_WITNESS].update(change)
            self.assertIsNone(
                verify_revision_scope(
                    fields, row["official_url"], {"kind": "enrollment", "value": "leave"}
                )
            )
        later = self.capture(text + "\n추가 조건: 별도 증빙 필요")
        self.assertNotIn(REVISION_WITNESS, later["evidence"])
        self.assertNotEqual(eligibility(later, {"enrollment": "leave"})["decision"], "ELIGIBLE")

    def test_integer_equivalence_preserves_period_date_and_anniversary(self):
        base = {"kind": "credits", "value": 10, "op": "gt", "period": "previous_term"}
        self.assertIs(equivalent_meaning(base, base | {"op": "gte", "value": 11}), True)
        self.assertIs(
            equivalent_meaning(base, base | {"op": "gte", "value": 11, "period": "cumulative"}),
            False,
        )
        months = {
            "kind": "residency_months",
            "op": "gt",
            "value": 10,
            "as_of": "2026-10-02",
            "region": "인천",
        }
        self.assertIs(equivalent_meaning(months, months | {"op": "gte", "value": 11}), False)

    def test_unclosed_matched_requirement_is_labelled_potential_only(self):
        row = self.capture("지원 자격: 재학생")
        potential = eligibility(row, {"enrollment": "enrolled"})
        self.assertEqual(
            (potential["decision"], potential["candidate_status"]),
            ("NEEDS_VERIFICATION", "POTENTIALLY_ELIGIBLE"),
        )
        unknown = eligibility(row, {})
        self.assertEqual(unknown["candidate_status"], "NEEDS_VERIFICATION")
