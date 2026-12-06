from dataclasses import replace
from unittest import TestCase

from chiron.core import ChironError
from chiron.research_extraction import (
    DOCUMENT_PROPOSAL,
    document_review_task,
    review_document_proposal,
    scoped_extraction_task,
)

from .test_research_extraction import ENROLLED, capture, grid


def claim(task, index=0, rule=ENROLLED):
    return {
        "schema": DOCUMENT_PROPOSAL,
        "task_sha256": task["task_sha256"],
        "claims": [{"segment_id": task["segments"][index]["segment_id"], "rule": rule}],
    }


class DocumentReviewTests(TestCase):
    def test_heading_layout_boundaries_and_later_exemption(self):
        for label in (
            "□ **신청자격**",
            "### ❏ 지원자격 및 신청대상",
            "1. 해외교류 지원 자격",
            "3. 자격 기준",
            "참여대상",
            "※ 최소자격",
        ):
            with self.subTest(label=label):
                doc = capture(
                    label + "\n- 재학생\n제출 서류\n- 추천서\n※ 휴학생은 재학 요건 면제", html=False
                )
                result = document_review_task(doc)
                self.assertTrue(result["review_available"])
                a, b = result["segments"]
                self.assertEqual(a["heading"]["quote"], label)
                self.assertEqual(a["citations"][0]["quote"], "- 재학생")
                self.assertEqual(b["role"], "context")
                self.assertIsNone(b["heading"])
                self.assertFalse(result["requirements_complete"])

    def test_unresolved_structure_and_attachments_are_review_only(self):
        doc = capture("지원 자격\n1. 재학생\n3. 대한민국 국적자\n제출서류", html=False)
        original = scoped_extraction_task(doc)
        t = document_review_task(doc, missing_attachments=1)
        self.assertTrue(t["review_available"])
        self.assertIn("LIST_STRUCTURE_UNRESOLVED", t["blockers"])
        self.assertIn("MISSING_ATTACHMENT", t["blockers"])
        r = review_document_proposal(doc, claim(t), missing_attachments=1)
        self.assertEqual(r["observations"][0]["local_rule"], ENROLLED)
        self.assertIsNone(r["required_rule"])
        self.assertFalse(r["requirements_complete"])
        self.assertEqual(original, scoped_extraction_task(doc))
        with self.assertRaisesRegex(ChironError, "changed"):
            review_document_proposal(doc, claim(t))

    def test_cross_revision_and_wrong_relationship_rejected(self):
        doc = capture("지원 자격\n- 재학생\n- 휴학생\n제출서류", html=False)
        task = document_review_task(doc)
        another = capture("지원 자격\n- 재학생\n- 휴학생\n제출서류\n정정", html=False)
        with self.assertRaises(ChironError):
            review_document_proposal(another, claim(task))
        damaged = replace(doc, document=replace(doc.document, content_sha256="0" * 64))
        with self.assertRaises(ChironError):
            document_review_task(damaged)
        bad = claim(
            task,
            rule={
                "operator": "all",
                "conditions": [ENROLLED, {"kind": "enrollment", "value": "leave"}],
            },
        )
        self.assertIsNone(review_document_proposal(doc, bad)["observations"][0]["local_rule"])
        with self.assertRaises(ChironError):
            review_document_proposal(doc, bad | {"claims": bad["claims"] * 2})

    def test_table_cells_remain_review_only(self):
        for doc in (
            capture(grid([["구분", "대상자", "증빙서류"], ["가", "재학생", "신청서"]])),
            capture("| 구분 | 지원 자격 |\n| --- | --- |\n| 나 | 재학생 |", html=False),
        ):
            t = document_review_task(doc)
            self.assertTrue(t["review_available"])
            self.assertEqual(len(t["segments"]), 1)
            self.assertIn("TABLE_SCOPE_UNRESOLVED", t["blockers"])
            self.assertIsNone(
                review_document_proposal(doc, claim(t))["observations"][0]["local_rule"]
            )

    def test_contact_and_context_do_not_become_positive_claims(self):
        doc = capture(
            "지원 자격\n재학생\nhttps://example.org/user\n연락 010-3333-5678\n제출 서류\n※ 성적 면제",
            html=False,
        )
        t = document_review_task(doc)
        self.assertNotIn("010-3333", str(t))
        self.assertNotIn("https://example", str(t))
        self.assertIn("SEGMENT_OMITTED", t["blockers"])
        self.assertIsNone(
            review_document_proposal(doc, claim(t, 1))["observations"][0]["local_rule"]
        )
        for body in ("지원자격 문의\n재학생", "우대조건\n학부 재학생", "※ 단, 휴학생은 면제"):
            self.assertFalse(document_review_task(capture(body, html=False))["review_available"])

    def test_separate_tracks_and_same_line_headings(self):
        doc = capture(
            "가. 학부 신청자격: 재학생\n나. 대학원 신청자격: 휴학생\n다. 제출서류", html=False
        )
        t = document_review_task(doc)
        a, b = t["segments"]
        self.assertNotEqual(a["heading"], b["heading"])
        self.assertIsNone(review_document_proposal(doc, claim(t))["observations"][0]["local_rule"])

    def test_adverse_section_context_is_inherited_until_new_heading(self):
        for label in (
            "지원 자격 (제외 대상)",
            "지원 자격 (면제 대상)",
            "정정 전 지원 자격",
            "지원 자격\n다음 학생은 지원 불가",
        ):
            doc = capture(label + "\n- 재학생\n제출서류", html=False)
            task = document_review_task(doc)
            result = review_document_proposal(doc, claim(task, -1))
            self.assertIsNone(result["observations"][0]["local_rule"], label)

    def test_use_only_cited_text_for_local_claim(self):
        doc = capture("지원 자격\n- 휴학생\n제출서류", html=False)
        blocks = tuple(
            replace(b, value="재학생") if b.text == "- 휴학생" else b for b in doc.document.blocks
        )
        altered = replace(doc, document=replace(doc.document, blocks=blocks))
        task = document_review_task(altered)
        obs = review_document_proposal(altered, claim(task))["observations"][0]
        self.assertIsNone(obs["local_rule"])
        self.assertNotIn("재학생", str(task))

    def test_attachment_revision_invalidates_a_pending_review(self):
        doc = capture("지원 자격\n- 재학생\n제출서류", html=False)
        ref = {
            "url": "https://example.org/private?query=not-for-output",
            "status": "captured",
            "sha256": "a" * 64,
        }
        t = document_review_task(doc, attachment_manifest=[ref])
        self.assertNotIn(ref["url"], str(t))
        for change in ({"sha256": "b" * 64}, {"url": ref["url"] + "/new"}, {"status": "missing"}):
            with self.assertRaisesRegex(ChironError, "changed"):
                review_document_proposal(doc, claim(t), attachment_manifest=[ref | change])
