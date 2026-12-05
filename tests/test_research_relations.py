from copy import deepcopy
from unittest import TestCase

from chiron.collectors.extraction import extract_detail
from chiron.eligibility import evaluate_rule
from chiron.research_relations import research_relation_review, verify_relation_review

from .support import notice, source
from .test_research_extraction import capture as excerpt_capture

HEADING = "[일반전형] 지원 자격: 다음 두 가지 조건을 모두 충족"
NOTE = "※ [일반전형] 제2항 「대한민국 국적자」는 「등록 장애인」인 경우 면제한다."
LIST = HEADING + "\n① 재학생\n② 대한민국 국적자"
BODY = LIST + "\n" + NOTE + "\n제출 서류"
ENROLLED = {"kind": "enrollment", "value": "enrolled"}
CITIZEN = {"kind": "citizenship", "value": "KR"}
EXEMPT = {"kind": "disability_registered", "value": True}


def capture(body, *, html=True, title="장학생 모집"):
    return excerpt_capture(body, html=html, title=title)


def read(text, group=None):
    return research_relation_review(capture(text, html=False), applicant_group=group)


class ScopedRelations(TestCase):
    def test_exemption_wraps_only_referenced_item_and_binds_every_path(self):
        d = capture(BODY, html=False)
        r = research_relation_review(d)
        self.assertTrue(verify_relation_review(d, r))
        self.assertEqual(
            r["expression"],
            {
                "operator": "all",
                "conditions": [ENROLLED, {"operator": "any", "conditions": [CITIZEN, EXEMPT]}],
            },
        )
        root, a, target, ordinary, waived = r["nodes"]
        self.assertEqual(
            [n["operator"] for n in r["nodes"]],
            ["all", "predicate", "any", "predicate", "predicate"],
        )
        self.assertEqual(
            [n["parent"] for n in r["nodes"]],
            [None, root["path"], root["path"], target["path"], target["path"]],
        )
        self.assertEqual(r["exceptions"][0]["target_path"], target["path"])
        self.assertEqual(r["exceptions"][0]["exception_path"], waived["path"])
        self.assertEqual(
            [n["citations"][0]["quote"] for n in (root, a, target, ordinary, waived)],
            [HEADING, "① 재학생", NOTE, "② 대한민국 국적자", NOTE],
        )
        self.assertTrue(
            all(
                n["citations"][0]["source_revision_sha256"] == d.document.content_sha256
                for n in r["nodes"]
            )
        )
        self.assertEqual(r["boundaries"][-1]["quote"], "제출 서류")
        self.assertFalse(r["requirements_complete"])
        unsupported = {
            "enrollment": "graduated",
            "eligibility_context": {"disability_registered": {"value": True}},
        }
        self.assertEqual(evaluate_rule(r["expression"], unsupported)[0], "unmet")

    def test_alternatives_and_negation_match_full_source_quantifier(self):
        for heading, operator in [
            ("다음 두 가지 조건 중 하나를 충족", "any"),
            ("다음 두 가지 조건 중 어느 하나에도 해당하지 않는 사람", "not"),
        ]:
            text = LIST.replace("다음 두 가지 조건을 모두 충족", heading) + "\n제출 서류"
            r = read(text)
            self.assertEqual(r["expression"]["operator"], operator)
            inner = r["expression"] if operator == "any" else r["expression"]["conditions"][0]
            self.assertEqual(inner, {"operator": "any", "conditions": [ENROLLED, CITIZEN]})
            self.assertEqual(r["nodes"][0]["citations"][0]["quote"], text.splitlines()[0])
            if operator == "not":
                self.assertEqual(r["nodes"][1]["operator"], "any")

    def test_sublist_group_does_not_distribute_to_the_other_branch(self):
        body = (
            HEADING + "\n① 재학생\n② 다음 두 가지 조건 중 하나를 충족"
            "\n  가. 대한민국 국적자\n  나. 등록 장애인\n제출 서류"
        )
        r = read(body)
        self.assertEqual(
            r["expression"],
            {
                "operator": "all",
                "conditions": [ENROLLED, {"operator": "any", "conditions": [CITIZEN, EXEMPT]}],
            },
        )
        child = r["nodes"][2]
        self.assertEqual(child["citations"][0]["quote"], "② 다음 두 가지 조건 중 하나를 충족")
        for sub in r["nodes"][3:]:
            self.assertEqual(sub["parent"], child["path"])
        self.assertFalse(r["exceptions"])

    def test_unbound_html_attachment_and_table_defer_structure(self):
        valid = "<p>" + HEADING + "</p><ol><li>재학생</li><li>대한민국 국적자</li></ol>"
        for other in (
            '<a href="https://public.example.org/board/file.pdf">첨부 안내.pdf</a>',
            "<table><tr><td>유형</td><td>예외</td></tr></table>",
        ):
            d = capture(valid + other + "<p>제출 서류</p>")
            r = research_relation_review(d)
            self.assertIsNone(r["expression"])
            self.assertFalse(verify_relation_review(d, r))

    def test_two_bounded_groups_require_separate_selection_and_shared_scope_is_unresolved(self):
        other = "[특별전형] 지원 자격: 다음 한 가지 조건을 모두 충족\n① 휴학생"
        body = BODY.replace("제출 서류", other + "\n제출 서류")
        self.assertIsNone(read(body)["expression"])
        general = read(body, "일반전형")
        self.assertEqual(general["exceptions"][0]["scope"], "일반전형")
        self.assertEqual(general["boundaries"][-1]["quote"], other.splitlines()[0])
        special = read(body, "특별전형")
        self.assertEqual(
            special["expression"]["conditions"], [{"kind": "enrollment", "value": "leave"}]
        )
        self.assertFalse(special["exceptions"])
        self.assertFalse(
            verify_relation_review(capture(body, html=False), special, applicant_group="일반전형")
        )
        self.assertIsNone(read(body.replace("특별전형", "공통"), "일반전형")["expression"])

    def test_missing_or_ambiguous_reference_and_omitted_section_boundary_defer(self):
        for changed in (
            BODY.replace("일반전형", "일반전형 또는 특별전형"),
            BODY.replace("제2항", "제1항"),
            BODY.replace("제2항", "다른 항목"),
            BODY.replace("「대한민국 국적자」", "「재학생」"),
            BODY.replace("※ [일반전형]", "※ [특별전형]"),
            BODY.replace("인 경우 면제한다.", "이면 우선 검토한다."),
            BODY.replace("제출 서류", "③ 제출 서류"),
            BODY.replace("두 가지", "세 가지"),
            BODY + "\n※ 별도의 대상자에게는 신청을 허용",
            BODY.replace(NOTE, NOTE + "\n" + NOTE),
            BODY.replace("모두 충족", "중 하나를 충족"),
            BODY.replace("재학생", "추가 심사 대상자"),
        ):
            with self.subTest(text=changed):
                r = read(changed)
                self.assertEqual(r["status"], "NEEDS_VERIFICATION")
                self.assertIsNone(r["expression"])
                self.assertEqual(r["nodes"], [])
        self.assertIsNone(
            research_relation_review(capture(BODY, html=False, title="일반전형 정정 안내"))[
                "expression"
            ]
        )

    def test_full_plaintext_required_for_outer_correction_and_qualified_title(self):
        title = "장학생 모집"
        header = "지원 자격: 다음 두 가지 조건을 모두 충족"
        lines = [header, "① 재학생", "② 대한민국 국적자", "제출 서류"]
        html = (
            "<main><article><h1>장학생 모집</h1><p>"
            + header
            + "</p><ol><li>재학생</li><li>대한민국 국적자</li></ol><p>제출 서류</p></article>"
            "<p>정정 안내: 장학금 신청자는 휴학생이어도 됩니다.</p></main>"
        )
        qualified = "장학생 모집 | 휴학생도 지원 가능"
        for listing, body, mime in (
            (title, html, "text/html"),
            (title, "\n".join([qualified, *lines]), "text/plain"),
            (qualified, "\n".join([qualified, *lines]), "text/plain"),
            (title, "\n".join(["※ 휴학생도 지원 가능", title, *lines]), "text/plain"),
            (title, "\n".join([title, *lines, "※ 휴학생도 지원 가능"]), "text/plain"),
            (title, "\n".join(lines), "text/plain"),
        ):
            with self.subTest(listing=listing, body=body):
                d = extract_detail(
                    notice("scope", title=listing), body, source=source(), content_type=mime
                )
                self.assertIsNone(research_relation_review(d)["expression"])
        for ending in ("\n", "\r\n"):
            d = extract_detail(
                notice("scope", title=title),
                ending.join([title, *lines]) + ending,
                source=source(),
                content_type="text/plain",
            )
            self.assertTrue(verify_relation_review(d, research_relation_review(d)))

    def test_tampered_or_stale_proof_cannot_authenticate_as_current(self):
        d = capture(BODY, html=False)
        r = research_relation_review(d)
        for field in ("nodes", "exceptions", "expression", "boundaries"):
            with self.subTest(field=field):
                altered = deepcopy(r)
                if field == "exceptions":
                    altered[field][0]["target_path"] = "required"
                elif field == "expression":
                    altered[field]["conditions"][1]["conditions"][1]["value"] = 1
                else:
                    altered[field][-1]["citations" if field == "nodes" else "quote"] = "무관한 인용"
                self.assertFalse(verify_relation_review(d, altered))
        newer = capture(BODY.replace("등록 장애인", "재학생"), html=False)
        self.assertFalse(verify_relation_review(newer, r))
        removed = capture(BODY.replace(NOTE + "\n", ""), html=False)
        self.assertFalse(verify_relation_review(removed, r))
        self.assertFalse(verify_relation_review(d, research_relation_review(removed)))
