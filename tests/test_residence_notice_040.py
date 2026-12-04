import json
import unittest

from chiron.collectors.extraction import extract_detail
from chiron.eligibility import evaluate_rule
from chiron.notice_semantics import condition_rule

from .support import notice, source
from .test_residence_scope_040 import profile


class NoticeResidenceScope(unittest.TestCase):
    def test_collector_preserves_qualified_korean_region_before_matching(self):
        base = notice(title="합성 모집")
        required = "서울특별시 강남구에 주민등록을 둔 학생"
        result = extract_detail(
            base,
            base.title + "\n지원 자격: " + required,
            source=source(),
            content_type="text/plain",
        ).record
        rule = json.loads(result.evidence["required_rule"].value)
        self.assertEqual(
            rule, {"kind": "region", "basis": "resident_registration", "value": "서울특별시 강남구"}
        )
        for legacy in (True, False):
            for owner, expected in [
                ("강남구", "met"),
                ("서울", "unknown"),
                ("서울 중구", "unmet"),
                ("중구", "unknown"),
            ]:
                with self.subTest(legacy=legacy, owner=owner):
                    self.assertEqual(evaluate_rule(rule, profile(owner, legacy))[0], expected)

    def test_normalized_space_and_disambiguation_except_for_the_issuer(self):
        current = condition_rule("현재 경기도　성남시  분당구에 실거주하는 학생")
        self.assertEqual(
            current, {"kind": "region", "basis": "current", "value": "경기도 성남시 분당구"}
        )
        self.assertEqual(
            evaluate_rule(current, profile("분당구", False, basis="current"))[0], "met"
        )
        for text, owner, expected in [
            ("서울 중구에 주민등록을 둔 학생", "서울특별시 중구", "met"),
            ("중구에 주민등록을 둔 학생", "서울특별시 중구", "unknown"),
            ("부산광역시 중구에 주민등록을 둔 학생", "서울 중구", "unmet"),
            ("서울특별시 강남구에 주민등록을 둔 학생 제외", "강남구", "unmet"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(
                    evaluate_rule(condition_rule(text), profile(owner, False))[0], expected
                )
        for text in [
            "부모가 서울특별시 강남구에 주민등록을 둔 학생",
            "부산광역시 강남구에 주민등록을 둔 학생",
            "서울특별시 강남구에 주민등록을 두지 않은 학생",
        ]:
            with self.subTest(text=text):
                self.assertEqual(condition_rule(text)["kind"], "unparsed")

    def test_registered_period_preserves_location_and_reference_date(self):
        rule = condition_rule("2026.10.01. 기준 서울 강남구에 주민등록을 두고 1년 이상 거주한 학생")
        self.assertEqual(
            rule,
            {
                "kind": "residency_months",
                "region": "서울 강남구",
                "basis": "resident_registration",
                "value": 12,
                "op": "gte",
                "as_of": "2026-10-01",
            },
        )
        self.assertEqual(
            evaluate_rule(
                rule, profile("강남구", False, since="2025-10-01", observed="2026-10-01")
            )[0],
            "met",
        )
