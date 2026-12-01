import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from chiron.collectors.extraction import extract_detail
from chiron.eligibility import evaluate_rule
from chiron.matching import eligibility
from chiron.notice_semantics import condition_rule
from chiron.opportunities import OpportunityStore

from .support import LATER, notice, scan, source

GROUP = "가상대학교 재학생 중 다자녀 가구"
RIGHT = f"ADsP 보유자 또는 ({GROUP})"
LEFT = f"({GROUP}) 또는 ADsP 보유자"
CERTIFIED = {"enrollment": "graduated", "certifications": ["ADsP"]}


def capture(text):
    base = notice(title="합성 지원사업")
    return extract_detail(
        base, base.title + "\n" + text, source=source(), content_type="text/plain"
    ).record


def revision_cases():
    """Independent of unittest assertions so the same inputs can run against the tagged source."""
    outcomes = {}
    for name, clause, profile in (
        ("parenthesized_right", RIGHT, CERTIFIED),
        ("parenthesized_left", LEFT, CERTIFIED),
        ("ungrouped_scope", RIGHT.replace("(", "").replace(")", ""), CERTIFIED),
        (
            "group_member",
            RIGHT,
            {
                "institution": "가상대학교",
                "enrollment": "enrolled",
                "certifications": [],
                "financial_context": {"multichild": True},
            },
        ),
        (
            "wrong_school",
            LEFT,
            {
                "institution": "다른대학교",
                "enrollment": "enrolled",
                "certifications": [],
                "financial_context": {"multichild": True},
            },
        ),
    ):
        outcomes[name] = evaluate_rule(condition_rule(clause), profile)[0]
    base = capture("지원 자격: 재학생")
    # (1) A different notice on the same official host. (2) A replacement body
    # for the same notice that withdraws the original restriction; history stays intact.
    other = replace(
        base,
        evidence={
            name: replace(row, url=base.url + "-other") if name != "title" else row
            for name, row in base.evidence.items()
        },
    )
    new = capture("정정 안내: 기존 자격 요건을 전면 폐지하였습니다.")
    extended = capture("지원 자격: 재학생\n신청은 휴학생도 가능합니다.")
    scoped = capture("공통\n지원 자격: 재학생\n프로그램 A\n지원 자격: ADsP 보유자")
    scoped_exception = capture("공통\n지원 자격: 재학생\n프로그램 A\n예외 대상: 추천받은 휴학생")
    scoped = replace(scoped, requirements_complete=True)
    # A real rc3 parse tree for RIGHT, persisted as it would be by the old collector.
    clause = capture("지원 자격: " + RIGHT)
    old_rule = {
        "operator": "all",
        "conditions": [
            {"kind": "enrollment", "value": "enrolled"},
            {"kind": "unparsed", "value": "ADsP 보유자 또는 (가상대학교"},
            {"kind": "unparsed", "value": "다자녀 가구)"},
        ],
    }
    persisted = replace(
        clause,
        evidence=clause.evidence
        | {
            "required_rule": replace(
                clause.evidence["required_rule"], value=json.dumps(old_rule, ensure_ascii=False)
            )
        },
    )
    for name, captures, profile in (
        ("foreign_notice", [other], {"enrollment": "leave"}),
        ("corrected_body", [base, new], {"enrollment": "leave"}),
        ("fresh_body", [base], {"enrollment": "leave"}),
        ("additional_applicants", [extended], {"enrollment": "leave"}),
        ("common_only_legacy_complete", [scoped], {"enrollment": "enrolled", "certifications": []}),
        ("exception_in_program", [scoped_exception], {"enrollment": "leave"}),
        ("persisted_old_tree", [persisted], CERTIFIED),
    ):
        with TemporaryDirectory() as temp:
            store = OpportunityStore(Path(temp))
            store.apply([scan(captures[0])])
            if len(captures) > 1:
                store.apply([scan(captures[1], observed=LATER)])
            opportunity = store.get(captures[0].key, history=True)
            decision = eligibility(opportunity, profile)
            outcomes[name] = decision["decision"]
            if name == "corrected_body":
                outcomes["retained_versions"] = len(opportunity["versions"])
            if name == "persisted_old_tree":
                outcomes["stored_clause_state"] = decision["confirmed_requirements"]
    return outcomes


EXPECTED = {
    "parenthesized_right": "met",
    "parenthesized_left": "met",
    "ungrouped_scope": "unknown",
    "group_member": "met",
    "wrong_school": "unmet",
    "foreign_notice": "NEEDS_VERIFICATION",
    "corrected_body": "NEEDS_VERIFICATION",
    "fresh_body": "INELIGIBLE",
    "additional_applicants": "NEEDS_VERIFICATION",
    "common_only_legacy_complete": "NEEDS_VERIFICATION",
    "exception_in_program": "NEEDS_VERIFICATION",
    "persisted_old_tree": "NEEDS_VERIFICATION",
    "stored_clause_state": "met",
    "retained_versions": 2,
}


class QualificationRevisionTest(TestCase):
    def test_qualification_regressions_at_store_and_clause_boundaries(self):
        actual = revision_cases()
        self.assertEqual(actual.keys(), EXPECTED.keys())
        for name, expected in EXPECTED.items():
            with self.subTest(case=name):
                self.assertEqual(actual[name], expected)
