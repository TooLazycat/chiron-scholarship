import unittest

from chiron.eligibility import evaluate_rule, private_financial_profile
from chiron.eligibility_context import private_eligibility_context


def profile(place, legacy, *, since=None, observed=None, basis="resident_registration"):
    if legacy:
        record = {"region": place, "basis": basis}
        if since:
            record["since"] = since
        return {"financial_context": private_financial_profile({"residence": record})}
    record = {"path": place.split()}
    if since:
        record["since"] = since
    if observed:
        record["as_of"] = observed
    return {"eligibility_context": private_eligibility_context({"residences": {basis: record}})}


class DistrictComparison(unittest.TestCase):
    def test_same_coverage_for_both_owner_profile_versions(self):
        rows = [
            ("강남구", "서울", "met"),
            ("서울특별시", "강남구", "unknown"),
            ("서울 강남구", "강남구", "met"),
            ("중구", "서울", "unknown"),
            ("중구", "중구", "unknown"),
            ("서울 중구", "중구", "unknown"),
            ("서울 중구", "서울시", "met"),
            ("서울 중구", "서울 강남구", "unmet"),
            ("부산 강남구", "서울", "unknown"),
            ("부산", "강남구", "unmet"),
            ("분당구", "경기도 성남시", "met"),
            ("광주광역시", "전남광주통합특별시", "unknown"),
            ("나주시", "전남광주통합특별시", "unknown"),
            ("북한산", "강남구", "unknown"),
            ("서울특별시", "미등록동", "unknown"),
        ]
        for legacy in (True, False):
            for owner, required, expected in rows:
                with self.subTest(owner=owner, required=required, legacy=legacy):
                    rule = {"kind": "region", "basis": "resident_registration", "value": required}
                    data = profile(owner, legacy)
                    self.assertEqual(evaluate_rule(rule, data)[0], expected)
                    self.assertEqual(evaluate_rule(rule | {"basis": "current"}, data)[0], "unknown")

    def test_date_and_period_are_not_extended_across_registry_boundaries(self):
        rule = {"kind": "region", "value": "전남광주통합특별시", "basis": "resident_registration"}
        row = profile("나주시", False, since="2025-02-01", observed="2026-12-04")
        for when, expected in [
            ("2026-06-30", "unknown"),
            ("2026-08-15", "met"),
            ("2026-12-04", "unknown"),
        ]:
            with self.subTest(when=when):
                self.assertEqual(evaluate_rule(rule | {"as_of": when}, row)[0], expected)
        self.assertEqual(
            evaluate_rule(rule | {"as_of": "2026-08-15"}, profile("나주시", True))[0], "unknown"
        )
        months = {
            "kind": "residency_months",
            "value": 12,
            "op": "gte",
            "region": "서울",
            "as_of": "2026-10-01",
            "basis": "resident_registration",
        }
        for legacy in (True, False):
            row = profile("강남구", legacy, since="2025-10-01", observed="2026-10-01")
            with self.subTest(legacy=legacy):
                self.assertEqual(evaluate_rule(months, row)[0], "met")
                self.assertEqual(evaluate_rule(months | {"as_of": "2026-09-30"}, row)[0], "unmet")
                self.assertEqual(evaluate_rule(months | {"region": "중구"}, row)[0], "unknown")
                broad = profile("서울", legacy, since="2025-10-01", observed="2026-10-01")
                self.assertEqual(evaluate_rule(months | {"region": "강남구"}, broad)[0], "unknown")
                moved = profile("나주시", legacy, since="2025-10-01", observed="2026-10-01")
                self.assertEqual(
                    evaluate_rule(months | {"region": "전남광주통합특별시"}, moved)[0], "unknown"
                )
