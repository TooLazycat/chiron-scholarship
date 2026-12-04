import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from chiron.career_memory import CareerMemory, LinkedCareerAccount
from chiron.core import ChironError
from chiron.eligibility import evaluate_rule, private_financial_profile, validate_rule
from chiron.eligibility_context import private_eligibility_context
from chiron.matching import eligibility
from chiron.service import Chiron
from tests.test_rc5_clarification import source


def verdict(rule, data):
    return evaluate_rule(rule, {"eligibility_context": data})[0]


class NewConditions(unittest.TestCase):
    def test_different_academic_score_scales_periods_and_terms_never_convert(self):
        data = private_eligibility_context(
            {
                "percentile": {"previous_term": {"value": "88", "term": "2026-1"}},
                "score_100": {"cumulative": {"value": "74.5"}},
            }
        )
        rule = {
            "kind": "percentile",
            "period": "previous_term",
            "term": "2026-1",
            "op": "gte",
            "value": 85,
        }
        self.assertEqual(verdict(rule, data), "met")
        self.assertEqual(verdict(rule | {"kind": "score_100"}, data), "unknown")
        self.assertEqual(verdict(rule | {"term": "2026-2"}, data), "unknown")
        self.assertEqual(verdict(rule | {"value": 89}, data), "unmet")
        gpa = {
            "kind": "gpa",
            "period": "previous_term",
            "term": "2026-1",
            "scale": 4.5,
            "op": "gte",
            "value": 3.0,
        }
        self.assertEqual(verdict(gpa, data), "unknown")
        fin = private_financial_profile(
            {
                "gpa": {"previous_term": {"value": 3.4, "scale": 4.5, "term": "2026-1"}},
                "credits": {"previous_term": {"value": 13, "term": "2026-1"}},
            }
        )
        self.assertEqual(evaluate_rule(gpa, {"financial_context": fin})[0], "met")
        self.assertEqual(
            evaluate_rule(gpa | {"term": "2026-2"}, {"financial_context": fin})[0], "unknown"
        )
        credits = {
            "kind": "credits",
            "period": "previous_term",
            "op": "gte",
            "value": 12,
            "term": "2026-2",
        }
        self.assertEqual(evaluate_rule(credits, {"financial_context": fin})[0], "unknown")

    def test_term_and_work_declarations_only_match_explicit_meanings(self):
        fields = {
            "completed_semesters": {"value": 4, "term": "2026-2"},
            "regular_semester_exceeded": {"value": False, "term": "2026-2"},
            "entry_type": {"value": "transfer", "term": "2026-1"},
            "work_study_status": {"value": "applied", "term": "2026-2"},
            "academic_term": "2026-2",
            "employment_status": "unemployed",
            "institution_type": "junior_college",
            "language_score": {"TOEIC": 785},
            "work_experience_months": {"계측": 13},
        }
        data = private_eligibility_context(fields)
        for rule, expected in [
            ({"kind": "completed_semesters", "op": "gte", "value": 4, "term": "2026-2"}, "met"),
            ({"kind": "completed_semesters", "op": "gt", "value": 4, "term": "2026-2"}, "unmet"),
            ({"kind": "regular_semester_exceeded", "value": False, "term": "2026-1"}, "unknown"),
            ({"kind": "work_study_status", "value": "selected", "term": "2026-2"}, "unknown"),
            ({"kind": "entry_type", "value": "transfer", "term": "2026-1"}, "met"),
            ({"kind": "academic_term", "value": "2026-2"}, "met"),
            ({"kind": "employment_status", "value": "employed"}, "unmet"),
            ({"kind": "institution_type", "value": "university"}, "unmet"),
            ({"kind": "language_score", "test": "TOEIC", "op": "gte", "value": 785}, "met"),
            ({"kind": "language_score", "test": "TOEFL", "op": "gte", "value": 85}, "unknown"),
            (
                {
                    "kind": "work_experience_months",
                    "domain": "계측",
                    "op": "between",
                    "value": [12, 18],
                },
                "met",
            ),
            (
                {"kind": "work_experience_months", "domain": "제조", "op": "gte", "value": 12},
                "unknown",
            ),
        ]:
            with self.subTest(rule=rule):
                self.assertEqual(verdict(rule, data), expected)
                self.assertEqual(verdict(rule, {}), "unknown")
        with self.assertRaises(ValueError):
            validate_rule({"kind": "percentile", "op": "gte", "value": 85})
        with self.assertRaises(ValueError):
            validate_rule({"kind": "disability_registered", "value": "false"})

    def test_registered_terms_exam_scales_credentials_and_reference_are_distinct(self):
        data = private_eligibility_context(
            {
                "registered_semesters": {"value": 6, "term": "2026-2"},
                "language_score": {"MOCK-EXAM": {"value": 4.5, "scale": 6}},
                "qualifications": {
                    "모의자격": {"status": "pending", "grade": "1급", "as_of": "2026-12-01"}
                },
                "activities": {"공식 실습": True},
                "references": {"지도교수": False},
            }
        )
        rows = [
            ({"kind": "registered_semesters", "op": "eq", "value": 6, "term": "2026-2"}, "met"),
            ({"kind": "completed_semesters", "op": "eq", "value": 6, "term": "2026-2"}, "unknown"),
            (
                {
                    "kind": "language_score",
                    "test": "MOCK-EXAM",
                    "scale": 6,
                    "op": "gte",
                    "value": 4.0,
                },
                "met",
            ),
            (
                {
                    "kind": "language_score",
                    "test": "MOCK-EXAM",
                    "scale": 120,
                    "op": "gte",
                    "value": 80,
                },
                "unknown",
            ),
            ({"kind": "language_score", "test": "MOCK-EXAM", "op": "gte", "value": 4}, "unknown"),
            (
                {"kind": "credential", "value": "모의자격", "grade": "1급", "as_of": "2026-12-01"},
                "unmet",
            ),
            (
                {"kind": "credential", "value": "모의자격", "grade": "1급", "as_of": "2027-01-01"},
                "unknown",
            ),
            ({"kind": "activity", "value": "공식 실습"}, "met"),
            ({"kind": "reference", "value": "지도교수"}, "unmet"),
            ({"kind": "reference", "value": "담당교수"}, "unknown"),
        ]
        for rule, outcome in rows:
            with self.subTest(rule=rule):
                self.assertEqual(verdict(rule, data), outcome)
        future = rows[6][0]
        self.assertEqual(evaluate_rule(future, {"certifications": ["모의자격"]})[0], "unknown")

    def test_contiguous_work_date_coverage_and_explicit_unavailability(self):
        job = {"kind": "work_period", "value": {"start": "2026-12-01", "end": "2026-12-10"}}
        weeks = [
            {"start": "2026-12-01", "end": "2026-12-05", "available": True},
            {"start": "2026-12-06", "end": "2026-12-10", "available": True},
        ]
        self.assertEqual(verdict(job, private_eligibility_context({"work_periods": weeks})), "met")
        self.assertEqual(
            verdict(job, private_eligibility_context({"work_periods": [weeks[0]]})), "unknown"
        )
        self.assertEqual(
            verdict(
                job,
                private_eligibility_context({"work_periods": [weeks[1] | {"available": False}]}),
            ),
            "unmet",
        )
        with self.assertRaises(ValueError):
            private_eligibility_context({"work_periods": [*weeks, weeks[0] | {"available": False}]})
        self.assertEqual(
            evaluate_rule(job, {"financial_context": {"work_available": True}})[0], "unknown"
        )

    def test_residence_basis_explicit_hierarchy_time_and_anniversary(self):
        data = private_eligibility_context(
            {
                "residences": {
                    "resident_registration": {
                        "path": ["인천광역시", "미추홀구"],
                        "since": "2025-12-04",
                        "as_of": "2026-12-04",
                    },
                    "current": {"path": ["서울특별시"], "as_of": "2026-12-04"},
                }
            }
        )
        place = {"kind": "region", "value": "인천", "basis": "resident_registration"}
        self.assertEqual(verdict(place, data), "met")
        self.assertEqual(verdict(place | {"basis": "current"}, data), "unmet")
        self.assertEqual(verdict(place | {"value": "인천 미추홀구"}, data), "met")
        self.assertEqual(verdict(place | {"value": "인천 미추홀구 용현동"}, data), "unknown")
        self.assertEqual(verdict(place | {"as_of": "2027-05-01"}, data), "unknown")
        self.assertEqual(verdict({"kind": "region", "value": "인천"}, data), "unknown")
        months = {
            "kind": "residency_months",
            "region": "인천",
            "basis": "resident_registration",
            "value": 12,
            "op": "gte",
            "as_of": "2026-12-04",
        }
        self.assertEqual(verdict(months, data), "met")
        self.assertEqual(verdict(months | {"as_of": "2026-12-03"}, data), "unmet")

    def test_minimum_questions_and_consent_never_derive_from_school(self):
        citizen = {"kind": "citizenship", "value": "KR"}
        disability = {"kind": "disability_registered", "value": True}
        self.assertEqual(verdict(citizen, {"institution_type": "university"}), "unknown")
        self.assertEqual(verdict(disability, {}), "unknown")
        either = {
            "operator": "any",
            "conditions": [citizen, {"kind": "enrollment", "value": "enrolled"}],
        }
        q = eligibility(source(either), {})["clarification"]["user_questions"]
        self.assertEqual([item["field"] for item in q], ["enrollment"])
        self.assertFalse(
            eligibility(source(either), {"enrollment": "enrolled"})["clarification"][
                "user_questions"
            ]
        )
        self.assertFalse(
            eligibility(source(citizen, complete=False), {})["clarification"]["user_questions"]
        )
        sensitive_only = eligibility(source(citizen), {})["clarification"]["user_questions"]
        self.assertEqual(sensitive_only[0]["field"], "citizenship")
        self.assertIn("선택", sensitive_only[0]["question"])


class EligibilityPrivacy(unittest.TestCase):
    def test_service_connector_default_never_returns_sensitive_leaf_verdict(self):
        with tempfile.TemporaryDirectory() as place:
            chiron = Chiron(Path(place))
            account = chiron.memory.create_account()
            owner = account["token"]
            chiron.memory.put_eligibility_context(
                owner,
                {"citizenship": ["CA"]},
                expected_version=0,
                confirmed=True,
                consent_fields=["citizenship"],
            )
            record = source({"kind": "citizenship", "value": "KR"}) | {
                "canonical_url": "https://example.edu/apply",
                "last_observed_at": "2026-12-04T09:00:00+00:00",
                "categories": [],
            }
            with patch.object(chiron.public, "get", return_value=record):
                normal = chiron.verify_eligibility(owner, "synthetic")
                local = chiron.verify_eligibility(owner, "synthetic", use_owner_context=True)
                linked = chiron.verify_eligibility(
                    LinkedCareerAccount(account["account_id"]), "synthetic"
                )
            self.assertEqual(normal["eligibility"]["decision"], "NEEDS_VERIFICATION")
            self.assertEqual(linked["eligibility"]["decision"], "NEEDS_VERIFICATION")
            self.assertEqual(local["eligibility"]["decision"], "INELIGIBLE")
            self.assertNotIn('"CA"', json.dumps(normal))
            self.assertNotIn('"CA"', json.dumps(local))

    def test_revocable_owner_only_no_raw_values_in_export_or_connected_subject(self):
        with tempfile.TemporaryDirectory() as place:
            memory = CareerMemory(Path(place))
            a = memory.create_account()
            other = memory.create_account()
            owner = a["token"]
            token_file = Path(place) / "client.token"
            memory.grant_client(owner, "synthetic-client", "read_write", token_file)
            client = token_file.read_text().strip()
            data = {
                "citizenship": ["CA"],
                "disability_registered": False,
                "employment_status": "unemployed",
            }
            args = {
                "expected_version": 0,
                "confirmed": True,
                "consent_fields": ["citizenship", "disability_registered"],
            }
            with self.assertRaises(ValueError):
                memory.put_eligibility_context(
                    owner, data, **(args | {"consent_fields": ["citizenship"]})
                )
            for subject in (client, LinkedCareerAccount(a["account_id"])):
                with self.assertRaises(ChironError):
                    memory.put_eligibility_context(subject, data, **args)
            summary = memory.put_eligibility_context(owner, data, **args)
            self.assertEqual(summary["version"], 1)
            self.assertNotIn("CA", str(summary))
            for subject in (client, LinkedCareerAccount(a["account_id"]), other["token"]):
                self.assertNotIn(
                    "eligibility_context",
                    memory.decision_profile_for(subject, include_sensitive=True),
                )
            for result in (
                memory.profile(owner, include_financial=True),
                memory.read(owner),
                memory.export(owner),
                memory.decision_profile_for(owner),
            ):
                self.assertNotIn("CA", json.dumps(result))
                self.assertNotIn("disability_registered", json.dumps(result))
            private = memory.decision_profile_for(owner, include_sensitive=True)
            self.assertEqual(
                evaluate_rule({"kind": "citizenship", "value": "CA"}, private)[0], "met"
            )
            self.assertEqual(
                evaluate_rule({"kind": "disability_registered", "value": True}, private)[0], "unmet"
            )
            with self.assertRaises(ChironError):
                memory.put_eligibility_context(owner, {}, confirmed=True, expected_version=0)
            summary = memory.put_eligibility_context(owner, {}, confirmed=True, expected_version=1)
            self.assertEqual(summary, {"version": 2, "provided_fields": [], "consented_fields": []})
            self.assertEqual(
                memory.decision_profile_for(owner, include_sensitive=True)["eligibility_context"],
                {},
            )
            with memory.db.transaction() as conn:
                stored = conn.execute("SELECT fields FROM eligibility_contexts").fetchall()
            self.assertEqual([r[0] for r in stored], ["{}"])
