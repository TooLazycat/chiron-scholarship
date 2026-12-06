from copy import deepcopy
from unittest import TestCase

from chiron.core import ChironError, digest
from chiron.semantic_review import host_task, inspect_response

from .test_research_extraction import ENROLLED, capture


def packet(body):
    d = capture(body, html=False)
    text = d.record.title + "\n" + body
    return {
        "id": d.record.external_id,
        "body": text,
        "title": d.record.title,
        "body_sha256": digest(text),
        "url": d.record.official_url,
        "content_type": "text/plain",
        "attachments": [],
        "observed_at": "2026-11-28T09:00:00+09:00",
        "as_of": "2026-11-28T12:00:00+09:00",
        "applicant_group": None,
        "source": {"name": "가상대학교", "official": True},
    }, d


def answer(case, *rules, tree=None):
    return {
        "task_sha256": host_task(case)["task_sha256"],
        "tree": tree,
        "claims": [[i, "required", [2], r] for i, r in enumerate(rules, 3)],
    }


class SemanticReview(TestCase):
    def test_private_or_unsupported_material_does_not_enter_task(self):
        case, _ = packet("지원 자격\n재학생\n전화번호 010-1234-5678\nhttps://example.org/private")
        t = host_task(case | {"profiles": "secret", "gold": "sealed"})
        self.assertEqual(t["omitted"], [4, 5])
        for value in ("010-", "https://", "secret", "sealed"):
            self.assertNotIn(value, str(t))
        with self.assertRaises(ChironError):
            host_task(case | {"body": "changed"})

    def test_incomplete_applicability_is_never_made_mandatory(self):
        case, d = packet(
            "지원 자격\n① 대학원 재학생\n② 대한민국 국적자\n제출 서류\n※ 편입생은 예외"
        )
        rules = [
            {"kind": "education_level", "value": "graduate"},
            {"kind": "citizenship", "value": "KR"},
        ]
        obj = answer(case, *rules, tree=["all", 2, 0, 1])
        out = inspect_response(case, d, obj)
        self.assertEqual([x["rule"] for x in out["observations"]], rules)
        self.assertIsNotNone(out["proposed_tree"])
        self.assertIsNone(out["required_rule"])
        self.assertFalse(out["requirements_complete"])
        for change in (
            {"attachments": [{"sha256": "a" * 64}]},
            {"as_of": "2026-11-29T09:00:00+09:00"},
            {"applicant_group": "다른 유형"},
        ):
            with self.assertRaises(ChironError):
                inspect_response(case | change, d, obj)

    def test_mismatched_or_inverted_numeric_claims(self):
        gpa = {"kind": "gpa", "period": "cumulative", "value": "3.5", "op": "gte", "scale": "4.5"}
        case, d = packet("신청 자격\n누적 평점 3.5/4.5 이상")
        self.assertEqual(len(inspect_response(case, d, answer(case, gpa))["observations"]), 1)
        for delta in (
            {"op": "lt"},
            {"period": "previous_term"},
            {"scale": "4.3"},
            {"value": "3.4"},
            {"term": "2025-1"},
        ):
            self.assertFalse(inspect_response(case, d, answer(case, gpa | delta))["observations"])

    def test_boundary_negation_scope_and_issuer_are_not_proofs(self):
        for body in (
            "지원 자격\n재학생 제외",
            "지원 자격\n결격사유\n재학생",
            "지원 자격\n신청 금지 대상\n재학생",
            "지원 자격\n재학생 및 휴학생의 부모",
            "지원 자격\n특별 가산점\n재학생",
            "지원 자격\n  ※ 참고\n재학생",
            "지원 자격 (면제 대상)\n재학생",
            "지원 자격\n재학생 또는 휴학생",
            "지원 자격\n재학생이 아닌 사람",
            "제출 서류\n재학생",
            "지원 자격\n휴학생",
            "지원 자격\n재학생 | 비고",
            "지원 자격\n다음은 지원 불가\n재학생",
            "지원 자격\n제출 방법\n재학생",
        ):
            case, d = packet(body)
            a = answer(case, ENROLLED)
            a["claims"][0][0] = len(case["body"].splitlines())
            self.assertFalse(inspect_response(case, d, a)["observations"], body)
        case, d = packet("지원 자격\n전국 모든 대학 재학생")
        a = answer(case, {"kind": "institution_name", "value": "가상대학교"})
        self.assertFalse(inspect_response(case, d, a)["observations"])

    def test_invalid_or_repeated_pointers_and_limits(self):
        case, d = packet("지원 자격\n재학생")
        a = answer(case, ENROLLED)
        for ptr in (True, 0, 1000):
            b = deepcopy(a)
            b["claims"][0][0] = ptr
            self.assertFalse(inspect_response(case, d, b)["candidates"])
        for tree in (["any", 2, 0, 0], ["not", 2, 0, 1], ["all", 1234, 0], True):
            self.assertIsNone(inspect_response(case, d, a | {"tree": tree})["proposed_tree"])
        with self.assertRaises(ChironError):
            inspect_response(case, d, a | {"claims": a["claims"] * 25})
