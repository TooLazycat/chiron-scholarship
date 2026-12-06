from dataclasses import replace
from unittest import TestCase

from chiron.collectors.attachments import parse_attachment
from chiron.collectors.extraction import extract_attachment
from chiron.eligibility import evaluate_rule
from chiron.research_relations import research_relation_review
from chiron.semantic_relations import verified_relations

from .support import source
from .test_research_extraction import grid
from .test_research_relations import BODY, CITIZEN, ENROLLED, EXEMPT, LIST, capture

SHARED = "공통 요건과 해당 전형 요건을 모두 충족"
COMMON = "[공통] 지원 자격: 다음 한 가지 조건을 모두 충족\n① 다자녀 가구"
GROUP = "일반전형"
URL = "https://public.example.org/guide.txt"
LINK = f'<a href="{URL}">지원 요건.txt</a>'
CROSS = f"<p>[{GROUP}] 본문과 붙임의 요건을 모두 충족</p><p>① 다자녀 가구</p>" + LINK
TABLE = [
    ("지원 유형", "필수 조건"),
    ("공통", "대한민국 국적자"),
    (GROUP, "재학생"),
    ("특별전형", "휴학생"),
]


def html(body, *, title="장학생 모집"):
    return f"<article><h1>{title}</h1>{body}</article>"


def joined(body=CROSS, annex=BODY, *, group=GROUP, title="장학생 모집"):
    d = capture(body)
    a = extract_attachment(
        d.record,
        parse_attachment((title + "\n" + annex).encode(), filename="guide.txt"),
        url=URL,
        source=source(),
    )
    return verified_relations(d, applicant_group=group, attachments=(a,), source_body=html(body))


class SemanticRelations(TestCase):
    def test_existing_tree_and_rebound_layout(self):
        d = capture(BODY, html=False)
        self.assertEqual(verified_relations(d), research_relation_review(d))
        blocks = list(d.document.blocks)
        blocks[1] = replace(blocks[1], value="휴학생")
        stale = replace(d, document=replace(d.document, blocks=tuple(blocks)))
        self.assertIsNone(verified_relations(stale)["expression"])
        self.assertIsNone(verified_relations(d, source_body="changed")["expression"])

    def test_shared_scope_preserves_local_alternative_or_exclusion(self):
        for phrase, op in (
            ("중 하나를 충족", "any"),
            ("중 어느 하나에도 해당하지 않는 사람", "not"),
        ):
            body = LIST.replace("을 모두 충족", " " + phrase) + "\n제출 서류"
            d = capture("\n".join([SHARED, COMMON, body]), html=False)
            self.assertIsNone(research_relation_review(d, applicant_group=GROUP)["expression"])
            review = verified_relations(d, applicant_group=GROUP)
            self.assertEqual(review["status"], "CORROBORATED", review)
            root = review["expression"]
            self.assertEqual(root["operator"], "all")
            self.assertEqual(root["conditions"][1]["operator"], op)
            self.assertEqual(review["nodes"][1]["applicant_group"], "공통")
            self.assertEqual(review["nodes"][1]["parent"], "required")
            self.assertFalse(review["requirements_complete"])

    def test_do_not_infer_common_conjunction_or_unassigned_exemption(self):
        for text in (
            COMMON + "\n" + BODY,
            SHARED + "\n" + COMMON + "\n" + BODY.replace("제2항", "제1항"),
            SHARED + "\n" + COMMON + "\n" + BODY + "\n※ 추가 예외",
            SHARED
            + "\n"
            + COMMON
            + "\n"
            + BODY.replace("다음 두 가지 조건을 모두 충족", "다음 자격"),
        ):
            self.assertIsNone(
                verified_relations(capture(text, html=False), applicant_group=GROUP)["expression"]
            )

    def test_bind_qualification_grid_only_with_a_physical_scope_and_explicit_all(self):
        body = f"<p>{SHARED}</p>" + grid(TABLE) + "<p>제출 서류</p>"
        d = capture(body)
        result = verified_relations(d, applicant_group=GROUP, source_body=html(body))
        self.assertEqual(result["status"], "CORROBORATED", result)
        self.assertEqual(
            result["expression"], {"operator": "all", "conditions": [CITIZEN, ENROLLED]}
        )
        self.assertEqual(
            [c["cell"] for c in result["nodes"][2]["citations"]], ["R1C1", "R1C2", "R3C1", "R3C2"]
        )
        self.assertIsNone(verified_relations(d, applicant_group=GROUP)["expression"])
        blocks = list(d.document.blocks)
        blocks[1] = replace(blocks[1], locator="stale")
        stale = replace(d, document=replace(d.document, blocks=tuple(blocks)))
        self.assertIsNone(
            verified_relations(stale, applicant_group=GROUP, source_body=html(body))["expression"]
        )
        for changed in (
            body.replace("모두 충족", "또는"),
            body.replace("필수 조건", "우대 조건"),
            body.replace("특별전형", "일반전형"),
            body.replace("<td>공통", "<td rowspan='2'>공통"),
            body + "<p>※ 정정 안내</p>",
            body + "<p>휴학생도 가능</p>",
        ):
            other = capture(changed)
            self.assertIsNone(
                verified_relations(other, applicant_group=GROUP, source_body=html(changed))[
                    "expression"
                ]
            )

    def test_overlapping_groups_in_unselected_rows_or_sections_leave_scope_open(self):
        for name in (
            "특별전형 및 일반전형",
            "일반 전형",
            "공통특별전형",
            "특별예외전형",
            "특별제외전형",
            "지역일반전형",
        ):
            with self.subTest(name=name):
                table = grid(TABLE[:3] + [(name, "휴학생")])
                body = f"<p>{SHARED}</p>{table}<p>제출 서류</p>"
                other = COMMON.replace("[공통]", f"[{name}]").replace("다자녀 가구", "휴학생")
                plain = "\n".join((LIST, other, "제출 서류"))
                shared = "\n".join((SHARED, COMMON, plain))
                for result in (
                    verified_relations(
                        capture(body), applicant_group=GROUP, source_body=html(body)
                    ),
                    verified_relations(capture(plain, html=False), applicant_group=GROUP),
                    verified_relations(capture(shared, html=False), applicant_group=GROUP),
                ):
                    self.assertIsNone(result["expression"])
                    self.assertEqual(result["status"], "NEEDS_VERIFICATION")

    def test_compatibility_digits_collide_only_for_the_same_program(self):
        for other, status in (("프로그램 ①", "NEEDS_VERIFICATION"), ("프로그램 ②", "CORROBORATED")):
            table = grid(TABLE[:2] + [("프로그램 1", "재학생"), (other, "휴학생")])
            body = f"<p>{SHARED}</p>{table}<p>제출 서류</p>"
            review = verified_relations(
                capture(body), applicant_group="프로그램 1", source_body=html(body)
            )
            self.assertEqual(review["status"], status)

    def test_exemption_in_attached_list_targets_only_one_item(self):
        result = joined()
        self.assertEqual(result["status"], "CORROBORATED", result)
        attachment_scope = result["expression"]["conditions"][1]
        self.assertEqual(
            attachment_scope["conditions"][1], {"operator": "any", "conditions": [CITIZEN, EXEMPT]}
        )
        paths = result["exceptions"][0]
        self.assertEqual(paths["target_path"], "required.conditions[1].conditions[1]")
        self.assertEqual(paths["exception_path"], paths["target_path"] + ".conditions[1]")
        self.assertEqual(
            {n["citations"][0]["source_revision_sha256"] for n in result["nodes"]},
            {result["source_sha256"], result["attachment_sha256"]},
        )
        self.assertFalse(result["requirements_complete"])
        self.assertEqual(
            evaluate_rule(result["expression"], {"enrollment": "graduated"})[0], "unmet"
        )

    def test_parent_revision_and_linked_bytes_must_both_match(self):
        original = capture(CROSS)
        revised_body = CROSS.replace("①", "1.")
        revised = capture(revised_body)
        child = extract_attachment(
            original.record,
            parse_attachment(("장학생 모집\n" + BODY).encode(), filename="guide.txt"),
            url=URL,
            source=source(),
        )
        tampered = replace(child, document=replace(child.document, content_sha256="0" * 64))
        for detail, attachment, raw in (
            (revised, child, html(revised_body)),
            (original, tampered, html(CROSS)),
            (original, replace(child, identity_confirmed=False), html(CROSS)),
            (original, child, html(revised_body)),
            (original, child, None),
        ):
            review = verified_relations(
                detail, applicant_group=GROUP, attachments=(attachment,), source_body=raw
            )
            self.assertEqual(review["status"], "NEEDS_VERIFICATION")
            self.assertIsNone(review["expression"])
            self.assertEqual(review["exceptions"], [])

    def test_missing_wrong_or_unlinked_attachment_cannot_close_the_tree(self):
        detail = capture(CROSS)
        self.assertIsNone(
            verified_relations(detail, source_body=html(CROSS), applicant_group=GROUP)["expression"]
        )
        for r in (
            joined(group="특별전형"),
            joined(title="장학생 신청 안내"),
            joined(body=CROSS.replace("다자녀 가구", "휴학생")),
            joined(body=CROSS.replace("모두 충족", "참조")),
            joined(body=CROSS.replace("guide.txt", "other.txt")),
            joined(annex=BODY + "\n※ 휴학생에게 면제한다"),
            joined(annex=BODY.replace("일반전형", "특별전형")),
            joined(annex=BODY.replace("제2항", "제1항")),
            joined(body=CROSS + "<p>추가 요건</p>"),
        ):
            self.assertIsNone(r["expression"])
            self.assertEqual(r["nodes"], [])
            self.assertTrue(r["blockers"])
