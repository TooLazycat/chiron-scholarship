"""The reviewer must keep every cited year, enrollment condition and missing fact."""

from chiron.collectors.extraction import extract_detail
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
from chiron.matching import eligibility
from chiron.reviewed_nodes import equivalent_meaning

from .support import WorkspaceTest, notice, scan, source


def years(*values):
    return {"kind": "year_in", "value": list(values)}


ENROLLED = {"kind": "enrollment", "value": "enrolled"}


def alternatives(*rules):
    return {"operator": "any", "conditions": list(rules)}


class YearScopeTests(WorkspaceTest):
    def capture(self, extra=""):
        record = notice(title="학년별 지원 안내")
        html = (
            "<article><h1>학년별 지원 안내</h1><section><h2>지원 자격</h2>"
            "<p>다음 중 하나 이상을 충족해야 합니다.</p>"
            "<ol><li>2~4학년</li><li>재학생</li></ol>"
            f"<p>추가 지원 요건이나 제외 사항은 없습니다.</p>{extra}</section></article>"
        )
        self.store.apply([scan(extract_detail(record, html, source=source()).record)])
        return self.store.get(record.key)

    def proposal(self, row, rule):
        task = extraction_task(row)
        return {
            "schema": PROPOSAL,
            **{k: task[k] for k in ("notice_id", "official_url", "task_sha256")},
            "claims": [
                {k: s[k] for k in ("segment_id", "role", "program", "locator", "quote")}
                | {"rule": rule}
                for s in task["segments"]
            ],
        }

    def test_partitioned_years_are_reviewed_stored_and_reread(self):
        row = self.capture()
        rule = alternatives(years(4), ENROLLED, years(2, 3))
        proposed = self.proposal(row, rule)
        for wrong in (
            alternatives(years(2, 3), ENROLLED),
            alternatives(years(2, 3, 4, 5), ENROLLED),
            alternatives(years(2, 3, 4)),
            {"operator": "all", "conditions": [years(2), years(3, 4), ENROLLED]},
        ):
            self.assertEqual(
                review_proposal(row, self.proposal(row, wrong))["status"], "CONFLICTING_EVIDENCE"
            )
        review = review_proposal(row, proposed)
        self.assertTrue(review["requirements_complete"])
        self.assertEqual(len(review["decision_trace"]["list_scope_proof"]["item_locators"]), 2)
        self.store.apply_eligibility_proposal(row["id"], proposed)
        saved = self.store.get(row["id"])
        for profile, decision in (
            ({"year": 3, "enrollment": "leave"}, "ELIGIBLE"),
            ({"year": 5, "enrollment": "enrolled"}, "ELIGIBLE"),
            ({"year": 5, "enrollment": "leave"}, "INELIGIBLE"),
            ({"enrollment": "leave"}, "NEEDS_VERIFICATION"),
            ({"year": 5}, "NEEDS_VERIFICATION"),
        ):
            self.assertEqual(eligibility(saved, profile)["decision"], decision)

    def test_bounded_scope_and_missing_year_under_negation(self):
        row = self.capture("<p>단, 별도 지역 기준이 적용됩니다.</p>")
        rule = alternatives(years(2, 3), years(4), ENROLLED)
        self.assertFalse(review_proposal(row, self.proposal(row, rule))["requirements_complete"])
        both = {"operator": "all", "conditions": [years(2), years(3)]}
        self.assertIs(equivalent_meaning(years(2, 3), both), False)
        negations = alternatives(years(2), {"operator": "not", "conditions": [years(3)]})
        self.assertIs(equivalent_meaning(years(2, 3), negations), False)
