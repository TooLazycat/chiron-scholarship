"""Plain-text notices keep their outline only in marker families and labels.

Real campus notices are often captured as text without indentation, e.g.
"1. 지원자격" / "가. 재학생" / "- 세부". These tests pin the structure recovery
that lets such notices reach the bounded LLM supplement step, and the cases
that must stay unresolved.
"""

import unittest

from chiron.collectors.document_structure import document_view
from chiron.collectors.extraction import _label
from chiron.collectors.office_rows import DocumentLine
from chiron.core import digest


def lines_view(*lines):
    return document_view(
        [DocumentLine(f"text line {i}", text) for i, text in enumerate(lines, 1)],
        notice_id="sample",
        url="https://public.example.org/sample",
        title="지원",
        content_sha256=digest("\n".join(lines)),
    )


class MarkerFamilyOutline(unittest.TestCase):
    def test_flat_korean_outline_nests_by_marker_family(self):
        view = lines_view(
            "1. 지원자격",
            "가. 3학년 재학생",
            "나. 직전학기 평점 3.5 이상",
            "* 재입학생은 신청 불가",
            "다. 선발 이력이 없는 자",
            "2. 선발인원: 1명",
        )
        self.assertEqual(view.issues, ())
        head, a, b, note, c, count = view.blocks
        self.assertEqual((a.parent, b.parent, c.parent), (head.id, head.id, head.id))
        self.assertEqual((note.parent, note.depth), (b.id, 2))
        self.assertEqual((count.group, count.ordinal), (head.group, 2))

    def test_interrupting_sentence_or_note_resumes_the_list(self):
        view = lines_view(
            "가. 추천인원 : 1명",
            "나. 추천대상 ※아래 요건을 모두 충족하여야 함",
            "2026학년도 정규학기 재학생",
            "※ 성적이 없는 경우 추천 불가",
            "다. 제출서류",
        )
        self.assertEqual(view.issues, ())
        self.assertEqual(view.blocks[0].group, view.blocks[-1].group)

    def test_wrapped_month_day_and_decorated_heading_are_not_markers(self):
        self.assertEqual(
            lines_view(
                "가. 신청기간: 2026. 10. 30.(금) 10:00 ~", "11. 4.(수) 15:00", "나. 방법"
            ).issues,
            (),
        )
        view = lines_view("□ 1. 신청기간", "○ 2026. 08. 19 ~ 2026. 09.30")
        self.assertEqual(view.issues, ())
        self.assertEqual(view.blocks[0].value, "신청기간")

    def test_real_gaps_stay_unresolved(self):
        # A skipped letter and a restarted list remain visible to reviewers.
        self.assertIn("LIST_SEQUENCE_UNCONFIRMED", lines_view("가. 갑", "다. 병").issues)
        self.assertIn(
            "LIST_SEQUENCE_UNCONFIRMED", lines_view("가. 갑", "나. 을", "가. 다시").issues
        )
        # A new family that does not start at its first ordinal is not a child list.
        self.assertIn("LIST_MARKER_SCOPE_UNCLEAR", lines_view("1. 갑", "다. 병").issues)
        # Without an interruption, a restarted ordinal is not silently resumed.
        self.assertIn("LIST_SEQUENCE_UNCONFIRMED", lines_view("가. 갑", "본문", "라. 정").issues)


class SourceBoundaries(unittest.TestCase):
    def test_dates_and_decorations_preserve_visible_source_offsets(self):
        raw = "□ 1. 공동 지원"
        block = lines_view(raw).blocks[0]
        self.assertEqual((block.text, block.value, block.marker), (raw, "공동 지원", "1."))
        self.assertTrue(block.locator.endswith(f"chars 0:{len(raw)}"))
        dated = "2026. 11. 4. 1. 본문에 인용한 표식"
        self.assertEqual(lines_view(dated).blocks[0].text, dated)

    def test_different_unordered_marks_are_not_positive_evidence_of_nesting(self):
        self.assertIn("LIST_MARKER_SCOPE_UNCLEAR", lines_view("• 조건", "◆ 세부").issues)
        blocks = lines_view("• 품목", "별도의 안내", "• 연락처").blocks
        self.assertNotEqual(blocks[0].group, blocks[2].group)

    def test_footnote_mark_needs_explicit_note_text(self):
        view = lines_view("○ 접수처", "* 기타 자세한 사항은 첨부파일을 확인 바랍니다.")
        self.assertEqual(view.issues, ())
        self.assertEqual(view.blocks[-1].kind, "footnote")
        self.assertIn("LIST_MARKER_SCOPE_UNCLEAR", lines_view("○ 접수처", "* 다른 항목").issues)

    def test_numbered_section_after_bullet_preamble(self):
        view = lines_view("- 안내", "1. 제목:", "- 자료", "2. 절차")
        self.assertEqual(view.issues, ())
        preamble, head, child, next_head = view.blocks
        self.assertIsNone(head.parent)
        self.assertNotEqual(preamble.group, child.group)
        self.assertEqual((child.parent, next_head.group), (head.id, head.group))
        self.assertIn("LIST_MARKER_SCOPE_UNCLEAR", lines_view("- 안내", "1. 자료").issues)

    def test_semantic_boundaries_cannot_resume_a_suspended_plain_list(self):
        for boundary in (
            DocumentLine("table boundary", "정보", table="연락처"),
            DocumentLine("heading boundary", "다른 항목", heading_level=2),
        ):
            with self.subTest(boundary=boundary):
                view = document_view(
                    [
                        DocumentLine("first", "가. 항목"),
                        DocumentLine("interruption", "※ 별도 안내"),
                        boundary,
                        DocumentLine("last", "나. 항목"),
                    ],
                    notice_id="synthetic",
                    url="https://public.example.org/sample",
                    content_sha256=digest("synthetic"),
                    title="지원",
                )
                self.assertIn("LIST_SEQUENCE_UNCONFIRMED", view.issues)
                self.assertNotEqual(view.blocks[0].group, view.blocks[-1].group)


class QualifiedEligibilityLabels(unittest.TestCase):
    def test_recommendation_and_qualified_labels_name_eligibility(self):
        for text in (
            "(재단)지원자격: 재학생",
            "5. (자체) 지원자격",
            "다. 추천대상",
            "공통 자격 요건",
        ):
            with self.subTest(text=text):
                self.assertEqual(_label(text)[0], "eligibility")
        for text in ("3. 추천인원: 5명", "(우대) 지원자격", "(예시)지원자격", "(가점)지원자격"):
            with self.subTest(text=text):
                self.assertNotEqual(_label(text)[0], "eligibility")
