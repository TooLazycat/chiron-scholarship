import json
import unittest
from dataclasses import replace
from pathlib import Path

from chiron.collectors.extraction import extract_detail
from chiron.core import Evidence, EvidenceStatus, digest
from chiron.eligibility import evaluate_rule, private_financial_profile, validate_rule
from chiron.notice_semantics import application_tracks, condition_rule, exclusion_rule

from .support import LATER, WorkspaceTest, notice, scan, source


class ScopedConditionsTest(unittest.TestCase):
    def test_synthetic_public_clauses_and_profiles(self):
        path = (
            Path(__file__).resolve().parents[1]
            / "benchmarks/scholarship/eligibility-regression.json"
        )
        fixtures = json.loads(path.read_text(encoding="utf-8"))
        for case in fixtures["cases"]:
            with self.subTest(case=case["id"]):
                profile = dict(fixtures["profiles"][case["profile"]])
                if "financial_context" in profile:
                    profile["financial_context"] = private_financial_profile(
                        profile["financial_context"]
                    )
                rule = validate_rule(condition_rule(case["clause"]))
                self.assertEqual(evaluate_rule(rule, profile)[0], case["expected"])

    def test_unlabelled_or_ambiguous_scope_cannot_reject_applicant(self):
        for clause in (
            "재학생 또는 휴학생 중 환경공학과 재학생",
            "재학생 또는 휴학생 제외",
            "졸업예정자는 제외하되 특정 학기에 한하여 허용",
            "2030년 2월 30일 기준 만 22세 이하",
            "직전 학기 평점 (4.5 만점) 8.5 이상",
        ):
            with self.subTest(clause=clause):
                verdict, _ = evaluate_rule(condition_rule(clause), {"enrollment": "graduated"})
                self.assertEqual(verdict, "unknown")
        self.assertEqual(
            evaluate_rule(exclusion_rule("휴학생 제외"), {"enrollment": "enrolled"})[0], "unknown"
        )

    def test_prior_award_purpose_needs_explicit_term_and_classification(self):
        rule = condition_rule("2030학년도 2학기 다른 생활비 장학금을 받는 학생 제외")
        for awards, expected in (
            ([], "met"),
            ([{"name": "합성 지원", "term": "2030-2"}], "unknown"),
            ([{"name": "합성 지원", "term": "2030-2", "purpose": "living"}], "unmet"),
            ([{"name": "합성 지원", "term": "2030-2", "purpose": "tuition"}], "met"),
            ([{"name": "합성 지원", "term": "2030-1", "purpose": "living"}], "met"),
        ):
            with self.subTest(awards=awards):
                info = private_financial_profile({"prior_awards": awards})
                state, checks = evaluate_rule(rule, {"financial_context": info})
                self.assertEqual(state, expected)
                self.assertTrue(checks[0]["under_negation"])
        self.assertEqual(evaluate_rule(rule, {})[0], "unknown")

    def test_scoped_exception_can_allow_only_explicitly_supported_alternative(self):
        clause = "졸업예정자는 제외하되 ADsP 보유자는 허용"
        rule = condition_rule(clause)
        for profile, expected in (
            ({"enrollment": "expected_graduate", "certifications": ["ADsP"]}, "met"),
            ({"enrollment": "expected_graduate", "certifications": []}, "unmet"),
            ({"enrollment": "expected_graduate"}, "unknown"),
            ({"enrollment": "enrolled"}, "met"),
        ):
            with self.subTest(profile=profile):
                self.assertEqual(evaluate_rule(rule, profile)[0], expected)

    def test_unverified_residence_basis_and_age_reference(self):
        clause = "2030.3.1. 기준 가상시에 주민등록을 두고 1년 이상 거주한 학생"
        profile = {"financial_context": {"residence": {"region": "가상시", "since": "2025-01-01"}}}
        self.assertEqual(evaluate_rule(condition_rule(clause), profile)[0], "unknown")
        profile["financial_context"]["residence"]["basis"] = "current"
        self.assertEqual(evaluate_rule(condition_rule(clause), profile)[0], "unknown")
        age = condition_rule("2030-03-01 기준 만 22세 미만")
        for value, when, expected in (
            (22, "2030-03-01", "unmet"),
            (21, "2030-03-01", "met"),
            (21, "2030-02-28", "unknown"),
        ):
            with self.subTest(value=value, when=when):
                self.assertEqual(
                    evaluate_rule(
                        age, {"financial_context": {"age_at_date": {"value": value, "as_of": when}}}
                    )[0],
                    expected,
                )


class QualificationEvidenceTest(WorkspaceTest):
    def test_track_specific_exclusions_and_exceptions_stay_with_source_program(self):
        record = notice(title="대학생 모집")
        body = (
            "대학생 모집\n프로그램 A\n지원 자격: 재학생\n제외 대상: 휴학생\n예외 대상: 별도 추천\n"
            "프로그램 B\n지원 자격: 수료생"
        )
        result = extract_detail(record, body, source=source(), content_type="text/plain")
        self.store.apply([scan(result.record)])
        fields = self.store.get(record.key)["evidence"]
        self.assertFalse(fields.get("excluded_conditions", {}).get("value"))
        self.assertFalse(fields.get("exception_conditions", {}).get("value"))
        tracks = {row["label"]: row["fields"] for row in application_tracks(fields)}
        self.assertEqual(tracks["프로그램 A"]["excluded_conditions"]["value"], "휴학생")
        self.assertEqual(tracks["프로그램 A"]["exception_conditions"]["value"], "별도 추천")
        self.assertNotIn("excluded_conditions", tracks["프로그램 B"])
        self.assertEqual(
            tracks["프로그램 A"]["excluded_conditions"]["content_sha256"], digest(body)
        )

    def test_new_exclusion_invalidates_previous_confirmed_rule_in_store(self):
        record = notice(title="대학생 모집")
        first = extract_detail(
            record, "대학생 모집\n지원 자격: 재학생", source=source(), content_type="text/plain"
        ).record
        self.store.apply([scan(replace(first, requirements_complete=True))])
        new_field = Evidence(
            "환경공학과",
            record.url,
            "첨부 1행",
            "attachment",
            EvidenceStatus.VERIFIED,
            quote="제외 대상: 환경공학과",
            content_sha256=digest("새 첨부"),
        )
        updated = replace(
            record,
            evidence={
                "eligibility": first.evidence["eligibility"],
                "excluded_conditions": new_field,
            },
        )
        self.store.apply([scan(updated, observed=LATER)])
        stored = self.store.get(record.key, history=True)
        self.assertFalse(stored["requirements_complete"])
        self.assertFalse(stored["evidence"].get("required_rule", {}).get("value"))
        self.assertEqual(len(stored["versions"]), 2)


class ExhaustiveDeclarationTest(WorkspaceTest):
    declaration = "신청 요건은 상기 두 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음."

    def capture(self, lines, base=None):
        base = base or notice(title="합성 학업 지원")
        return extract_detail(
            base, base.title + "\n" + "\n".join(lines), source=source(), content_type="text/plain"
        ).record

    def test_closed_rule_needs_exact_count_and_source_bound_evidence(self):
        lines = ["지원 자격: 재학생", "필수 조건: 직전 학기 13학점 이상 이수자", self.declaration]
        result = self.capture(lines)
        proof = result.evidence["requirements_attestation"]
        self.assertTrue(result.requirements_complete)
        self.assertEqual(
            (proof.value, proof.quote, proof.locator), ("2", self.declaration, "text line 4")
        )
        self.assertEqual(proof.content_sha256, result.evidence["required_rule"].content_sha256)
        for variations in (
            lines[:-1],
            [*lines[:-1], self.declaration.replace("두 개", "세 개")],
            [*lines[:-1], self.declaration.replace("제외 대상과 ", "")],
            ["프로그램 A", *lines],
            ["지원 자격: 재학생 또는 휴학생", *lines[1:]],
            ["지원 자격: 세부 사항은 전화 문의", *lines[1:]],
            ["지원 자격: 직전 학기 GPA 3.0 이상", *lines[1:]],
            [*lines, "서류 검토 결과에 따라 추가 지원 제외 기준이 적용됨"],
            [*lines, "제외 대상: 환경공학과"],
            [*lines, "예외 대상: 별도 추천"],
        ):
            with self.subTest(lines=variations):
                item = self.capture(variations)
                self.assertFalse(item.requirements_complete)
                self.assertNotIn("requirements_attestation", item.evidence)

    def test_additional_attachment_and_changed_detail_revoke_completeness(self):
        complete = self.capture(["지원 자격: 재학생", "필수 조건: ADsP 소지자", self.declaration])
        self.store.apply([scan(complete)])
        self.assertTrue(self.store.get(complete.key)["requirements_complete"])
        with_link = replace(
            complete,
            evidence=complete.evidence
            | {
                "attachment_1": Evidence(
                    "https://public.example.org/f.pdf",
                    complete.url,
                    "link",
                    "visible-link",
                    EvidenceStatus.VERIFIED,
                    quote="첨부 1",
                    content_sha256=complete.evidence["title"].content_sha256,
                )
            },
        )
        blocked = self.capture(
            ["지원 자격: 재학생", "필수 조건: ADsP 소지자", self.declaration], with_link
        )
        self.assertFalse(blocked.requirements_complete)
        updated = self.capture(["합성 안내문의 내용이 갱신되었습니다"], complete)
        self.store.apply([scan(updated, observed=LATER)])
        public = self.store.get(complete.key)
        self.assertFalse(public["requirements_complete"])
        self.assertNotIn("requirements_attestation", public["evidence"])

    def test_other_source_additional_restriction_blocks_attestation(self):
        item = self.capture(["지원 자격: 재학생", "필수 조건: ADsP 소지자", self.declaration])
        self.store.apply([scan(item)])
        other = replace(
            notice(title=item.title),
            evidence={
                "excluded_conditions": Evidence(
                    "근로 장학생",
                    item.url,
                    "text line 2",
                    "detail-labelled-text",
                    EvidenceStatus.VERIFIED,
                    quote="제외 대상: 근로 장학생",
                    content_sha256=digest("다른 공식 관측"),
                )
            },
        )
        self.store.apply([scan(other, publisher=source("other"), observed=LATER)])
        self.assertFalse(self.store.get(item.key)["requirements_complete"])


class TruthTableTest(unittest.TestCase):
    def test_residency_strict_and_inclusive_bounds_use_the_anniversary_day(self):
        def check(since, when, wording):
            clause = f"{when} 기준 가상시에 1년 {wording} 거주한 학생"
            profile = {"financial_context": {"residence": {"region": "가상시", "since": since}}}
            return evaluate_rule(condition_rule(clause), profile)[0]

        for day, answers in (
            ("2030-03-09", ("unmet", "unmet", "met", "met")),
            ("2030-03-10", ("met", "unmet", "met", "unmet")),
            ("2030-03-11", ("met", "met", "unmet", "unmet")),
        ):
            for op, expected in zip(("이상", "초과", "이하", "미만"), answers, strict=True):
                with self.subTest(day=day, op=op):
                    self.assertEqual(check("2029-03-10", day, op), expected)
        self.assertEqual(check("2028-02-29", "2029-02-28", "이상"), "unknown")

    def test_major_labels_retain_the_discipline_syllable(self):
        rule = condition_rule("환경공학과 재학생")
        for value, expected in (
            ("환경공학", "met"),
            ("환경공학과", "met"),
            ("환경공", "unknown"),
            ("환경공전공", "unknown"),
            ("경제학과", "unmet"),
        ):
            with self.subTest(value=value):
                self.assertEqual(
                    evaluate_rule(rule, {"major": value, "enrollment": "enrolled"})[0], expected
                )

    def test_three_valued_compositions_and_strict_thresholds(self):
        from itertools import product

        kinds = ("multichild", "work_available")
        p, q = ({"kind": kind, "value": True} for kind in kinds)
        and_table = (
            "unmet",
            "unmet",
            "unmet",
            "unmet",
            "unknown",
            "unknown",
            "unmet",
            "unknown",
            "met",
        )
        or_table = ("unmet", "unknown", "met", "unknown", "unknown", "met", "met", "met", "met")
        not_table = {False: "met", None: "unknown", True: "unmet"}
        for n, (left, right) in enumerate(product((False, None, True), repeat=2)):
            info = dict(zip(kinds, (left, right), strict=True))
            profile = {"financial_context": {k: v for k, v in info.items() if v is not None}}
            for op, expected in (("all", and_table[n]), ("any", or_table[n])):
                with self.subTest(left=left, right=right, op=op):
                    self.assertEqual(
                        evaluate_rule({"operator": op, "conditions": [p, q]}, profile)[0], expected
                    )
            self.assertEqual(
                evaluate_rule({"operator": "not", "conditions": [p]}, profile)[0], not_table[left]
            )
        for symbol, truth in (
            ("미만", "unmet"),
            ("초과", "unmet"),
            ("이하", "met"),
            ("이상", "met"),
        ):
            clause = "직전 학기 13학점 " + symbol
            self.assertEqual(
                evaluate_rule(
                    condition_rule(clause),
                    {"financial_context": {"credits": {"previous_term": 13}}},
                )[0],
                truth,
            )
