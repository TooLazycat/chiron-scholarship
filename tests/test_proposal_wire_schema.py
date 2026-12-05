import hashlib
import json
import unittest
from importlib.util import find_spec
from pathlib import Path

from chiron.eligibility import BOOL_KINDS, COUNTS, TEXT_KINDS, validate_rule
from chiron.eligibility_context import ENUMS, EXTENDED_KINDS, TERM_FIELDS
from chiron.hybrid_extraction import proposal_schema

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(find_spec("jsonschema"), "optional Draft 2020-12 schema validator")
class WireRuleContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from jsonschema import Draft202012Validator

        schema = proposal_schema()
        Draft202012Validator.check_schema(schema)
        cls.proposal = Draft202012Validator(schema)
        cls.rule = Draft202012Validator(
            {"$defs": schema["$defs"], "$ref": "#/$defs/rule"},
            format_checker=Draft202012Validator.FORMAT_CHECKER,
        )

    def test_valid_examples_cover_every_effective_kind(self):
        rows = []
        for kind in TEXT_KINDS:
            value = {"graduation_by": "2026-03-01", "prior_award_type": "living"}.get(kind, "예시")
            rows.append({"kind": kind, "value": value})
        rows.extend({"kind": kind, "value": False} for kind in BOOL_KINDS)
        for kind, maximum in COUNTS.items():
            row = {"kind": kind, "op": "between", "value": [0, maximum]}
            if kind == "credits":
                row["period"] = "previous_term"
            rows.append(row)
        rows.extend({"kind": kind, "value": sorted(values)[0]} for kind, values in ENUMS.items())
        for kind, values in TERM_FIELDS.items():
            if isinstance(values, set):
                rows.append({"kind": kind, "value": sorted(values)[0], "term": "2026-1"})
        rows.extend(
            [
                {
                    "kind": "gpa",
                    "op": "between",
                    "value": ["03.0", 4.5],
                    "period": "previous_term",
                    "scale": "4.5",
                },
                {"kind": "year_in", "value": [1, 8]},
                {"kind": "percentile", "op": "gte", "value": "00100.0", "period": "cumulative"},
                {
                    "kind": "score_100",
                    "op": "between",
                    "value": ["00001.0001", 100],
                    "period": "previous_term",
                },
                {"kind": "registered_semesters", "op": "gt", "value": 2, "term": "2026-1"},
                {"kind": "completed_semesters", "op": "eq", "value": 0},
                {"kind": "regular_semester_exceeded", "value": False, "term": "2026-1"},
                {"kind": "disability_registered", "value": True},
                {
                    "kind": "language_score",
                    "op": "gte",
                    "value": 800,
                    "test": "TOEIC",
                    "scale": 990,
                },
                {"kind": "work_experience_months", "op": "gte", "value": 12, "domain": "검사"},
                {"kind": "citizenship", "value": "KR"},
                {"kind": "academic_term", "value": "2026-2"},
                {"kind": "activity", "value": "학회"},
                {"kind": "reference", "value": "담당자 추천"},
                {"kind": "work_period", "value": {"start": "2026-01-05", "end": "2026-01-07"}},
                {"kind": "prior_award", "value": "장학금 이름", "term": "2026-1"},
                {"kind": "credential", "value": "전기기사", "grade": "기사", "as_of": "2026-03-01"},
                {"kind": "region", "value": "인천", "basis": "current", "as_of": "2026-03-01"},
            ]
        )
        self.assertEqual(
            {r["kind"] for r in rows},
            TEXT_KINDS | BOOL_KINDS | set(COUNTS) | EXTENDED_KINDS | {"gpa", "year_in"},
        )
        rows.append(
            {"operator": "not", "conditions": [{"operator": "any", "conditions": rows[:2]}]}
        )
        for row in rows:
            with self.subTest(row=row):
                self.assertEqual(validate_rule(row), row)
                self.rule.validate(row)

    def test_rejects_unexpected_fields_missing_context_and_wrong_value_domains(self):
        bad = [
            {"kind": "enrollment", "value": "enrolled", "term": "2026-2"},
            {"kind": "prior_award_type", "value": "장학금 이름"},
            {"kind": "citizenship", "value": "kr"},
            {"kind": "citizenship", "value": "KR", "op": "eq"},
            {"kind": "registered_semesters", "op": "gte", "value": 101},
            {"kind": "completed_semesters", "op": "gte", "value": "2"},
            {"kind": "employment_status", "value": "other"},
            {"kind": "entry_type", "value": "graduating"},
            {"kind": "work_study_status", "value": "no_answer"},
            {"kind": "disability_registered", "value": "true"},
            {"kind": "regular_semester_exceeded", "value": True, "term": "2026-3"},
            {"kind": "work_experience_months", "op": "eq", "value": 1},
            {"kind": "language_score", "op": "eq", "value": 100, "test": "A", "scale": "0.00"},
            {"kind": "score_100", "op": "eq", "value": 80},
            {"kind": "percentile", "op": "eq", "value": "100.001", "period": "cumulative"},
            {"kind": "gpa", "op": "eq", "value": "11", "period": "previous_term", "scale": 4.5},
            {"kind": "aid_bracket", "op": "between", "value": 8},
            {"kind": "aid_bracket", "op": "eq", "value": [0, 10]},
            {"kind": "aid_bracket", "op": "between", "value": [0, 10, 11]},
            {"kind": "credits", "op": "eq", "value": 4},
            {"kind": "graduation_by", "value": "2026-02-30"},
            {"kind": "year_in", "value": [0]},
            {"kind": "credential", "value": "전기", "grade": 3},
            {"kind": "work_period", "value": {"start": "2026-02-03"}},
            {"operator": "not", "conditions": [{"kind": "year_in", "value": [2]}] * 2},
            {"operator": "all", "conditions": []},
        ]
        for row in bad:
            with self.subTest(row=row):
                self.assertFalse(self.rule.is_valid(row))
                with self.assertRaises(ValueError):
                    validate_rule(row)

    def test_cross_field_ordering_remains_in_runtime(self):
        rows = [
            {"kind": "aid_bracket", "op": "between", "value": [9, 4]},
            {"kind": "gpa", "value": 4.4, "scale": 4.0, "period": "previous_term", "op": "gte"},
            {"kind": "work_period", "value": {"start": "2026-02-03", "end": "2026-02-02"}},
        ]
        for row in rows:
            with self.subTest(row=row):
                self.rule.validate(row)
                with self.assertRaises(ValueError):
                    validate_rule(row)

    def test_frozen_model_proposals_fail_at_the_wire_for_the_same_three_cases(self):
        directory = ROOT / "verification/copilot-040/real-eligibility"
        raw = (directory / "D-raw.json").read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            "d15e192668285c497d8bd45fae0a230dabf140d61014e22c1cfad0a56ff7bd7b",
        )
        historical = json.loads((directory / "D-validation.json").read_bytes())
        cases = json.loads(raw)
        accepted = {key for key, data in cases.items() if self.proposal.is_valid(data["proposal"])}
        self.assertEqual(len(cases), 5)
        self.assertEqual(
            accepted,
            {k for k, status in historical.items() if status.get("status") == "NEEDS_VERIFICATION"},
        )
        self.assertEqual(len(accepted), 2)
        score = json.loads((directory / "D-scores.json").read_bytes())["official"][
            "decision_accuracy"
        ]
        self.assertEqual((score["numerator"], score["denominator"]), (39, 70))
