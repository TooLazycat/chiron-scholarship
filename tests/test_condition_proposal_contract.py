from copy import deepcopy
from unittest import TestCase

from chiron.collectors.extraction import extract_detail
from chiron.core import ChironError
from chiron.eligibility import evaluate_rule
from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_for_storage, review_proposal
from chiron.notice_semantics import condition_rule

from .support import WorkspaceTest, notice, scan, source


class TypedSourceTests(TestCase):
    def test_interval_keeps_both_edges_and_exact_term(self):
        text = "학자금 지원구간 3구간~8구간 (2027년 2학기)"
        rule = condition_rule(text)
        self.assertEqual(
            rule, {"kind": "aid_bracket", "op": "between", "value": [3, 8], "term": "2027-2"}
        )
        for value, term, expected in (
            (2, "2027-2", "unmet"),
            (3, "2027-2", "met"),
            (8, "2027-2", "met"),
            (9, "2027-2", "unmet"),
            (4, "2026-2", "unknown"),
        ):
            profile = {"financial_context": {"aid_bracket": {"value": value, "term": term}}}
            self.assertEqual(evaluate_rule(rule, profile)[0], expected)
        self.assertEqual(condition_rule("학자금 지원구간 8~3구간")["kind"], "unparsed")
        self.assertEqual(condition_rule("학자금 지원구간 3~8구간 또는")["kind"], "unparsed")

    def test_scores_are_not_interchangeable_and_period_is_compulsory(self):
        tests = [
            ("2027-2학기 직전학기 백분위 80점 이상", "percentile", "previous_term"),
            ("2027-2학기 누적 100점 만점 환산 점수 80점 이상", "score_100", "cumulative"),
        ]
        for text, kind, period in tests:
            rule = condition_rule(text)
            self.assertEqual((rule["kind"], rule["period"], rule["term"]), (kind, period, "2027-2"))

            def result(field, p, term, val, rule=rule):
                return evaluate_rule(
                    rule, {"eligibility_context": {field: {p: {"term": term, "value": val}}}}
                )[0]

            self.assertEqual(result(kind, period, "2027-2", 80), "met")
            self.assertEqual(result(kind, period, "2027-2", 79), "unmet")
            self.assertEqual(result(kind, period, "2027-1", 95), "unknown")
            self.assertEqual(
                result("score_100" if kind == "percentile" else "percentile", period, "2027-2", 95),
                "unknown",
            )
        self.assertEqual(condition_rule("백분위 80점 이상")["kind"], "unparsed")
        self.assertEqual(condition_rule("직전 두 학기 평균 백분위 80점 이상")["kind"], "unparsed")
        gpa = condition_rule("직전학기 평점 3.2/4.3 이상")
        profile = {
            "financial_context": {"gpa": {"previous_term": {"value": "4.0", "scale": "4.5"}}}
        }
        self.assertEqual(evaluate_rule(gpa, profile)[0], "unknown")

    def test_never_infer_sensitive_status_participation_or_equivalent_qualifications(self):
        self.assertEqual(condition_rule("등록 장애인")["kind"], "disability_registered")
        self.assertEqual(condition_rule("장애인 가족")["kind"], "unparsed")
        self.assertEqual(condition_rule("국내 거주 학생")["kind"], "unparsed")
        self.assertEqual(condition_rule("대한민국 국적자로 추정되는 학생")["kind"], "unparsed")
        self.assertEqual(condition_rule("등록 학기 수 4학기 이상")["kind"], "registered_semesters")
        self.assertEqual(condition_rule("이수 학기 수 4학기 이상")["kind"], "completed_semesters")
        rule = condition_rule("2027-2학기 국가근로장학금 신청자")
        for stage, term, expected in (
            ("applied", "2027-2", "met"),
            ("selected", "2027-2", "unknown"),
            ("applied", "2027-1", "unknown"),
        ):
            profile = {"eligibility_context": {"work_study_status": {"value": stage, "term": term}}}
            self.assertEqual(evaluate_rule(rule, profile)[0], expected)


class RuntimeProposalContract(WorkspaceTest):
    def item(self, text, number="101"):
        record = notice(number, title="합성 공통 검증 공고")
        pub = source()
        extracted = extract_detail(
            record, record.title + "\n" + text, source=pub, content_type="text/plain"
        )
        self.store.apply([scan(extracted.record, publisher=pub)])
        return self.store.get(record.key)

    def proposal(self, item, rules):
        task = extraction_task(item)
        return {k: task[k] for k in ("notice_id", "official_url", "task_sha256")} | {
            "schema": PROPOSAL,
            "claims": [
                {k: s[k] for k in ("quote", "role", "program", "locator", "segment_id")}
                | {"rule": rules(s)}
                for s in task["segments"]
            ],
        }

    def test_review_only_recognizes_named_endpoints_with_closed_source(self):
        quote = "2027-2학기 학자금 지원구간 범위: 하한 3구간, 상한 8구간 (양 끝 포함)"
        self.assertEqual(condition_rule(quote)["kind"], "unparsed")
        item = self.item("지원 자격: " + quote)
        expected = {"kind": "aid_bracket", "term": "2027-2", "op": "between", "value": [3, 8]}
        for proposed in (
            expected,
            {
                "operator": "all",
                "conditions": [
                    expected | {"op": "gte", "value": 3},
                    expected | {"op": "lte", "value": 8},
                ],
            },
        ):
            receipt = review_proposal(item, self.proposal(item, lambda _, rule=proposed: rule))
            self.assertEqual(receipt["status"], "CORROBORATED")
            self.assertEqual(receipt["required_rule"], expected)
            self.assertFalse(receipt["requirements_complete"])
        for altered in (
            expected | {"value": [0, 8]},
            expected | {"op": "lte", "value": 8},
            expected | {"term": "2027-1"},
        ):
            rejected = review_proposal(item, self.proposal(item, lambda _, rule=altered: rule))
            self.assertEqual(rejected["status"], "CONFLICTING_EVIDENCE")
            self.assertIsNone(rejected["required_rule"])
        unknown = self.item("지원 자격: " + quote + " 단, 조정 가능", "102")
        result = review_proposal(unknown, self.proposal(unknown, lambda _: expected))
        self.assertEqual(result["status"], "NEEDS_VERIFICATION")
        self.assertIsNone(result["required_rule"])

    def test_joined_quotes_do_not_establish_joint_logic_or_allow_reused_scopes(self):
        item = self.item("지원 자격: 대한민국 국적자\n지원 자격: 재학생")
        t = extraction_task(item)
        self.assertEqual(
            [s["quote"] for s in t["segments"]], ["지원 자격: 대한민국 국적자", "지원 자격: 재학생"]
        )
        self.assertTrue(all(s.get("combined_scope_unknown") for s in t["segments"]))
        data = self.proposal(item, lambda s: condition_rule(s["text"]))
        review = review_proposal(item, data)
        self.assertTrue(all(r["status"] == "CORROBORATED" for r in review["claims"]))
        self.assertEqual(review["status"], "NEEDS_VERIFICATION")
        with self.assertRaises(ChironError):
            review_for_storage(item, data)
        for key in ["role", "locator", "program", "quote"]:
            changed = deepcopy(data)
            changed["claims"][0][key] = "other"
            with self.assertRaises(ChironError):
                review_proposal(item, changed)
        changed = deepcopy(item)
        row = changed["evidence"]["eligibility"]
        row["quote"] = "지원 자격: 재학생\n지원 자격: 대한민국 국적자"
        self.assertIn("MULTIPLE_LOCATORS_REQUIRED", extraction_task(changed)["blockers"])
        with self.assertRaises(ChironError):
            review_proposal(changed, data)
        row["content_sha256"] = "a" * 64
        self.assertIn("UNBOUND_SOURCE_SEGMENT", extraction_task(changed)["blockers"])

    def test_preference_and_exclusion_cannot_become_mandatory_positive_atoms(self):
        item = self.item("지원 자격: 재학생\n우대 조건: 등록 장애인\n지원 제외: 졸업생")
        data = self.proposal(item, lambda s: condition_rule(s["text"]))
        receipt = review_proposal(item, data)
        self.assertEqual(receipt["status"], "CORROBORATED")
        conditions = receipt["required_rule"]["conditions"]
        self.assertNotIn({"kind": "disability_registered", "value": True}, conditions)
        self.assertIn(
            {"operator": "not", "conditions": [{"kind": "enrollment", "value": "graduated"}]},
            conditions,
        )
        corrected = self.item("지원 자격: 재학생\n예외 조건: 기관장의 별도 승인", "103")
        self.assertIsNone(
            review_proposal(
                corrected, self.proposal(corrected, lambda s: condition_rule(s["text"]))
            )["required_rule"]
        )
