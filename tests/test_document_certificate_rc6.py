"""Coverage must survive readback only while the precise list and its authority survive."""

from copy import deepcopy

from chiron.collectors.extraction import extract_detail
from chiron.completeness import (
    attests_reviewed_rule,
    document_certificate,
    requirement_completeness,
)
from chiron.core import EvidenceStatus, json_text
from chiron.matching import eligibility

from .support import LATER, WorkspaceTest, notice, scan, source


class DocumentCertificateTest(WorkspaceTest):
    def captured(self, *lines):
        record = notice(title="합성 등록지원 공고")
        detail = extract_detail(
            record, "\n".join((record.title, *lines)), source=source(), content_type="text/plain"
        )
        self.store.apply([scan(detail.record)])
        return self.store.get(record.key)

    def either(self):
        return self.captured(
            "지원 자격: 다음 조건 중 하나 이상 충족",
            "① 재학생",
            "② 휴학생",
            "다른 자격은 없습니다.",
        )

    def test_or_returns_operator_and_atom_spans_without_requesting_an_irrelevant_profile(self):
        opp = self.either()
        result = eligibility(opp, {"enrollment": "leave", "private_unused": "private-marker"})
        self.assertEqual(result["decision"], "ELIGIBLE")
        self.assertEqual(result["clarification"]["user_questions"], [])
        proof = result["completeness"]["certificate"]
        self.assertTrue(proof["complete"])
        nodes = proof["nodes"]
        self.assertEqual([n["op"] for n in nodes], ["any", "predicate", "predicate"])
        self.assertEqual([n["parent"] for n in nodes], [None, "required", "required"])
        self.assertEqual([n["quote"] for n in nodes[1:]], ["① 재학생", "② 휴학생"])
        self.assertEqual(
            {check["path"] for check in result["checks"]}, {n["path"] for n in nodes[1:]}
        )
        self.assertNotIn("private-marker", json_text(result))
        missing = eligibility(opp, {})
        self.assertEqual(
            missing["decision_trace"]["supplement"]["route"], "USER_INFORMATION_REQUIRED"
        )
        self.assertEqual(len(missing["clarification"]["user_questions"]), 1)

    def test_cross_notice_document_scope_and_node_edits_invalidate_both_decisions(self):
        opp = self.either()
        for row, name, change in (
            ("title", "url", "https://example.edu/elsewhere"),
            ("requirements_coverage", "content_sha256", "0" * 64),
            ("requirements_coverage", "quote", "다른 학기의 자격 요건"),
            ("eligibility", "quote", "다른 사업의 신청 조건"),
            ("requirement_node_02", "quote", "② 졸업생"),
            ("requirement_node_02", "locator", "wrong section"),
            ("requirement_node_01", "status", "partial"),
            ("required_rule", "locator", "another root"),
            ("eligibility", "locator", "other programme"),
        ):
            with self.subTest(row=row, attribute=name):
                other = deepcopy(opp)
                other["evidence"][row][name] = change
                for status in ("enrolled", "graduated"):
                    self.assertEqual(
                        eligibility(other, {"enrollment": status})["decision"], "NEEDS_VERIFICATION"
                    )
        for change in (
            "missing leaf",
            "extra leaf",
            "notice id",
            "program scope",
            "parent",
            "OR as AND",
        ):
            with self.subTest(change=change):
                other = deepcopy(opp)
                fields = other["evidence"]
                if change == "missing leaf":
                    fields.pop("requirement_node_01")
                elif change == "extra leaf":
                    fields["requirement_node_03"] = fields["requirement_node_02"]
                elif change == "notice id":
                    other["id"] = "different opportunity"
                elif change == "program scope":
                    fields["requirements_coverage"]["value"] = fields["requirements_coverage"][
                        "value"
                    ].replace('"program":null', '"program":"other"')
                elif change == "parent":
                    row = fields["requirement_node_01"]
                    row["value"] = row["value"].replace('"parent":"required"', '"parent":"other"')
                else:
                    row = fields["required_rule"]
                    row["value"] = row["value"].replace('"operator":"any"', '"operator":"all"')
                self.assertFalse(requirement_completeness(other)["complete"])
                self.assertEqual(
                    eligibility(other, {"enrollment": "graduated"})["decision"],
                    "NEEDS_VERIFICATION",
                )

    def test_conflicting_identity_and_conflicting_node_are_visible_as_conflicts(self):
        for key in ("title", "requirements_coverage", "requirement_node_01"):
            with self.subTest(key=key):
                opp = self.either()
                opp["evidence"][key]["status"] = EvidenceStatus.CONFLICT
                self.assertEqual(
                    eligibility(opp, {"enrollment": "leave"})["decision"], "CONFLICTING_EVIDENCE"
                )

    def test_a_stored_composed_rule_cannot_claim_a_new_interpretation_without_its_review(self):
        opp = self.captured(
            "지원 자격: 다음 조건 중 하나 충족",
            "① 재학생",
            "② 학적 상태: 휴학",
            "다른 자격은 없습니다.",
        )
        rule = deepcopy(eligibility(opp, {})["rule"])
        self.assertEqual(rule["conditions"][1]["kind"], "unparsed")
        rule["conditions"][1] = {"kind": "enrollment", "value": "leave"}
        self.assertTrue(attests_reviewed_rule(opp, rule))
        opp["evidence"]["required_rule"]["value"] = json_text(rule)
        self.assertFalse(document_certificate(opp)["rule_matches"])
        self.assertEqual(
            eligibility(opp, {"enrollment": "leave"})["decision"], "NEEDS_VERIFICATION"
        )

    def test_valid_document_cannot_override_a_later_failed_refresh(self):
        opp = self.either()
        rule = eligibility(opp, {})["rule"]
        self.assertTrue(attests_reviewed_rule(opp, rule))
        opp["freshness"]["latest_source_scans"][source().id] = {
            "failure_code": "TLS",
            "checked_at": LATER,
        }
        current = requirement_completeness(opp)["certificate"]
        self.assertTrue(document_certificate(opp)["complete"])
        self.assertTrue(current["document_complete"])
        self.assertFalse(current["complete"])
        self.assertIn("SOURCE_STALE", current["reasons"])
        self.assertFalse(attests_reviewed_rule(opp, rule))
        self.assertEqual(
            eligibility(opp, {"enrollment": "graduated"})["decision"], "NEEDS_VERIFICATION"
        )

    def test_only_known_context_gaps_in_a_closed_and_allow_an_independent_failure(self):
        heading = "지원 자격: 다음 조건을 모두 충족"
        opp = self.captured(
            heading, "① 재학생", "② 직전 학기 GPA 3.0 이상", "다른 자격은 없습니다."
        )
        incomplete = eligibility(opp, {"enrollment": "enrolled"})
        self.assertFalse(incomplete["requirements_complete"])
        self.assertIn("GPA_SCALE_UNSPECIFIED", incomplete["uncertainty_reasons"])
        self.assertEqual(eligibility(opp, {"enrollment": "graduated"})["decision"], "INELIGIBLE")
        for lines in (
            ("① 재학생", "② 별도 심사 통과자", "다른 자격은 없습니다."),
            ("① 재학생", "② 직전 학기 GPA 3.0 이상", "다만 특별전형은 예외로 한다."),
        ):
            with self.subTest(lines=lines):
                opp = self.captured(heading, *lines)
                self.assertEqual(
                    eligibility(opp, {"enrollment": "graduated"})["decision"], "NEEDS_VERIFICATION"
                )
