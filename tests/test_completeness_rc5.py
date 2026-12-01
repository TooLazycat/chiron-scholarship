import copy
import unittest

from chiron.collectors.extraction import extract_detail
from chiron.completeness import requirement_completeness
from chiron.core import EvidenceStatus
from chiron.matching import eligibility

from .support import BASE_TIME, LATER, notice, source

CLOSURE = "지원 자격은 위 한 가지가 전부이며 추가 요건, 제외 기준, 첨부 서류는 없습니다."
WINDOW = "신청기간: 2026-11-23 09:00 ~ 2026-12-22 18:00"


def capture(*lines):
    record = notice(title="합성 학업 지원")
    result = extract_detail(
        record, "\n".join((record.title, *lines)), source=source(), content_type="text/plain"
    ).record
    return {
        "evidence": {key: row.export(BASE_TIME) for key, row in result.evidence.items()},
        "official_url": result.official_url,
        "requirements": [],
        "requirements_complete": result.requirements_complete,
        "source_ids": [source().id],
    }


class SourceCompletenessTest(unittest.TestCase):
    def test_one_declared_clause_can_hold_nested_logic_and_an_independent_date_window(self):
        for clause in ("재학생 또는 휴학생", "(재학생 또는 휴학생) 및 다자녀 가구"):
            with self.subTest(clause=clause):
                opp = capture("지원 자격: " + clause, CLOSURE, WINDOW)
                self.assertTrue(opp["requirements_complete"])
                proof = opp["evidence"]["requirements_attestation"]
                self.assertEqual((proof["quote"], proof["locator"]), (CLOSURE, "text line 3"))
                self.assertEqual(
                    proof["content_sha256"], opp["evidence"]["title"]["content_sha256"]
                )
                self.assertEqual(requirement_completeness(opp)["state"], "COMPLETE")
        for text in ("신청기간: 2026-12-22까지. 추후 통보할 조건이 있음", "미확인 단서"):
            with self.subTest(extra=text):
                self.assertFalse(
                    capture("지원 자격: 재학생 또는 휴학생", CLOSURE, text)["requirements_complete"]
                )

    def test_matching_one_alternative_cannot_attest_an_unresolved_sibling(self):
        for clause, reason in (
            ("재학생 또는 별도 심사 통과자", "RULE_UNPARSED"),
            ("재학생 또는 8구간 이하", "TERM_UNSPECIFIED"),
            ("재학생 또는 직전 학기 GPA 3.0 이상", "GPA_SCALE_UNSPECIFIED"),
        ):
            with self.subTest(clause=clause):
                opp = capture("지원 자격: " + clause, CLOSURE)
                coverage = requirement_completeness(opp)
                self.assertEqual(coverage["reason_fields"][reason], ["required_rule"])
                self.assertFalse(coverage["complete"])
                self.assertEqual(
                    eligibility(opp, {"enrollment": "enrolled"})["decision"], "NEEDS_VERIFICATION"
                )

    def test_exclusions_clash_with_explicit_absence_of_exclusions(self):
        opp = capture("지원 자격: 졸업예정자는 제외하되 ADsP 보유자는 허용", CLOSURE)
        self.assertEqual(requirement_completeness(opp)["state"], "CONFLICTING_EVIDENCE")
        self.assertEqual(
            eligibility(opp, {"enrollment": "enrolled"})["decision"], "CONFLICTING_EVIDENCE"
        )

    def test_reference_to_missing_attachment_and_pending_correction_have_distinct_evidence(self):
        opp = capture(
            "지원 자격: 재학생", "※ 추가 요건은 첨부 문서 참조", "※ 지원 자격은 추후 변경 예정"
        )
        coverage = requirement_completeness(opp)
        self.assertEqual(
            coverage["reason_fields"]["ATTACHMENT_UNVERIFIED"], ["requirements_review_attachment"]
        )
        self.assertEqual(
            coverage["reason_fields"]["CORRECTION_UNCONFIRMED"], ["requirements_review_correction"]
        )
        review = opp["evidence"]["requirements_review_attachment"]
        review["value"] = "untrusted verbatim content"
        self.assertNotIn(review["value"], requirement_completeness(opp)["reasons"])

    def test_current_attestation_rejects_wrong_source_hash_status_and_missing_official_url(self):
        original = capture("지원 자격: 재학생 또는 휴학생", CLOSURE)
        for field, prop, value in (
            ("required_rule", "content_sha256", "0" * 64),
            ("eligibility", "url", "https://different.example.org/notice"),
            ("title", "status", EvidenceStatus.UNVERIFIED),
            ("requirements_attestation", "method", "unreviewed"),
        ):
            with self.subTest(field=field, prop=prop):
                opp = copy.deepcopy(original)
                opp["evidence"][field][prop] = value
                self.assertFalse(requirement_completeness(opp)["complete"])
        self.assertFalse(requirement_completeness(original | {"official_url": None})["complete"])

    def test_failed_scan_affects_issuing_source_only_and_expires_after_verification(self):
        opp = capture("지원 자격: 재학생 또는 휴학생", CLOSURE)
        scans = {"other": {"failure_code": "DNS", "checked_at": LATER}}
        opp["freshness"] = {"latest_source_scans": scans}
        self.assertTrue(requirement_completeness(opp)["complete"])
        scans[source().id] = {"failure_code": "TLS", "checked_at": LATER}
        self.assertIn("SOURCE_STALE", requirement_completeness(opp)["reasons"])
        scans[source().id] = {"failure_code": None, "status": "BLOCKED", "checked_at": LATER}
        self.assertIn("SOURCE_STALE", requirement_completeness(opp)["reasons"])
        scans[source().id]["checked_at"] = "2026-11-27T06:00:00Z"
        self.assertTrue(requirement_completeness(opp)["complete"])

    def test_additional_required_source_has_its_own_refresh_time(self):
        opp = capture(
            "지원 자격: 재학생", "필수 조건: ADsP 보유자", CLOSURE.replace("한 가지", "두 개")
        )
        self.assertTrue(requirement_completeness(opp)["complete"])
        opp["source_ids"].append("secondary")
        opp["freshness"] = {
            "qualification_sources": {"required_conditions": "secondary"},
            "latest_source_scans": {"secondary": {"failure_code": "TLS", "checked_at": LATER}},
        }
        review = requirement_completeness(opp)
        self.assertEqual(review["reason_fields"]["SOURCE_STALE"], ["required_conditions"])
        self.assertEqual(
            eligibility(opp, {"enrollment": "enrolled", "certifications": ["ADsP"]})["decision"],
            "NEEDS_VERIFICATION",
        )

    def test_combined_rule_cannot_omit_a_separate_verified_exclusion(self):
        opp = capture("지원 자격: 재학생", CLOSURE)
        opp["evidence"].pop("requirements_attestation")
        opp["evidence"]["excluded_conditions"] = opp["evidence"]["eligibility"] | {
            "value": "환경공학과",
            "quote": "제외 대상: 환경공학과",
        }
        verdict = eligibility(opp, {"enrollment": "enrolled", "major": "환경공학과"})
        self.assertEqual(verdict["decision"], "NEEDS_VERIFICATION")
        self.assertIn("RULE_SCOPE_UNCONFIRMED", verdict["uncertainty_reasons"])
