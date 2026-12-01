import re
import unittest

from chiron.collectors.attachments import parse_attachment
from chiron.collectors.document_structure import document_view
from chiron.collectors.extraction import extract_attachment, extract_detail
from chiron.collectors.office_rows import DocumentLine
from chiron.core import digest

from .support import notice, source
from .test_extraction import pack


def article(html):
    record = notice(title="학업 지원")
    return extract_detail(
        record, "<article><h1>학업 지원</h1>" + html + "</article>", source=source()
    )


def visible_lines(*lines):
    return document_view(
        [DocumentLine(f"text line {i}", text) for i, text in enumerate(lines, 1)],
        notice_id="sample",
        url="https://public.example.org/sample",
        title="지원",
        content_sha256=digest("\n".join(lines)),
    )


class DocumentStructureRC6(unittest.TestCase):
    def test_inline_original_glyph_quote_and_span_survive_normalization(self):
        for labels in (
            ("①", "②"),
            ("1.", "2."),
            ("1)", "2)"),
            ("가.", "나."),
            ("가)", "나)"),
            ("•", "•"),
        ):
            with self.subTest(labels=labels):
                body = f"지원 조건: 다음 중 하나  {labels[0]} 재학 중인  학생  {labels[1]} 휴학생"
                view = visible_lines(body)
                head, first, second = view.blocks
                self.assertEqual(
                    (head.text, first.value, second.value),
                    ("지원 조건: 다음 중 하나", "재학 중인  학생", "휴학생"),
                )
                self.assertEqual((first.marker, second.marker), labels)
                self.assertEqual([first.ordinal, second.ordinal], [1, 2])
                self.assertEqual(first.group, second.group)
                self.assertEqual(len({b.locator for b in view.blocks}), 3)
                for block in view.blocks:
                    start, end = map(int, re.search(r"chars (\d+):(\d+)$", block.locator).groups())
                    self.assertEqual(body[start:end], block.text)
                self.assertFalse(view.issues)

    def test_selected_html_keeps_semantic_lists_headings_and_inert_references(self):
        body = (
            "<nav><ul><li>메뉴</li></ul></nav><h3>지원 요건</h3>"
            "<ol><li>아래 사항 중 하나<ul><li>선택 가</li><li>선택 나</li></ul></li>"
            "<li>공통 사항</li></ol><a href='/f/guide.pdf'>안내.pdf</a>"
        )
        view = article(body).document
        self.assertEqual(view.blocks[0].heading_level, 3)
        self.assertTrue(all("메뉴" not in b.text for b in view.blocks))
        parent, a, b, common = [v for v in view.blocks if v.kind == "item"]
        self.assertEqual((a.parent, b.parent), (parent.id, parent.id))
        self.assertEqual((a.depth, b.depth, common.depth), (1, 1, 0))
        self.assertEqual((a.group, parent.group), (b.group, common.group))
        self.assertNotEqual(parent.group, a.group)
        self.assertEqual((parent.ordered, a.ordered), (True, False))
        self.assertEqual(common.ordinal, 2)
        self.assertFalse(view.issues)
        self.assertEqual(len(view.attachments), 1)
        self.assertEqual(
            view.content_sha256, digest("<article><h1>학업 지원</h1>" + body + "</article>")
        )
        revised = article(body.replace("선택 나", "선택 다")).document
        self.assertEqual(view.document_id, revised.document_id)
        self.assertNotEqual(view.content_sha256, revised.content_sha256)

    def test_numbering_loss_in_html_is_observable(self):
        for html, issue in [
            ("<ol start='3'><li>내용</li></ol>", "LIST_SEQUENCE_UNCONFIRMED"),
            ("<ol><li>갑</li><li value='4'>을</li></ol>", "LIST_SEQUENCE_UNCONFIRMED"),
            ("<ol reversed><li>갑</li></ol>", "HTML_LIST_DAMAGED"),
            ("<ol><li>갑</li><li></li></ol>", "HTML_LIST_DAMAGED"),
            ("<ol><li>갑</li><li hidden>숨은 항목</li></ol>", "HTML_LIST_DAMAGED"),
            ("<ol><li>갑</li></ol><ol></ol>", "HTML_LIST_DAMAGED"),
            ("<ul><li>갑</li>항목 밖의 조건</ul>", "HTML_LIST_DAMAGED"),
            ("<ul><li>갑</li><li>을", "HTML_LIST_DAMAGED"),
            ("<p>필수<a href='#fn3'>[3]</a></p>", "FOOTNOTE_SCOPE_UNRESOLVED"),
        ]:
            with self.subTest(html=html):
                self.assertIn(issue, article(html).document.issues)

    def test_article_callouts_and_visual_content_cannot_disappear_from_coverage(self):
        outer = "<aside>서울 거주자에 한함</aside><img src='logo.svg'>"
        notice_body = "<article><h1>학업 지원</h1><p>지원 안내</p>{}</article>"
        for fragment, issue in [
            ("<aside>단, 서울 거주자</aside>", "ARTICLE_REGION_UNREAD"),
            ("<footer>단, 서울 거주자</footer>", "ARTICLE_REGION_UNREAD"),
            ("<img src='criteria.png' alt='서울 거주자'>", "VISUAL_CONTENT_UNVERIFIED"),
            ("<img src='poster.png'>", "VISUAL_CONTENT_UNVERIFIED"),
            ("<svg><text>서울 거주자</text></svg>", "VISUAL_CONTENT_UNVERIFIED"),
        ]:
            with self.subTest(fragment=fragment):
                view = extract_detail(
                    notice(title="학업 지원"), outer + notice_body.format(fragment), source=source()
                ).document
                self.assertEqual(view.issues, (issue,))
        view = extract_detail(
            notice(title="학업 지원"), outer + notice_body.format(""), source=source()
        ).document
        self.assertFalse(view.issues)

    def test_indentation_sequence_and_date_or_decimal_text(self):
        view = visible_lines("1. 공통 조건", "   가) 유형 A", "   나) 유형 B", "2. 준비 서류")
        head, a, b, docs = view.blocks
        self.assertEqual((a.parent, b.parent, head.group), (head.id, head.id, docs.group))
        self.assertFalse(view.issues)
        self.assertIn("LIST_SEQUENCE_UNCONFIRMED", visible_lines("① 갑 ③ 병").issues)
        self.assertIn("EMPTY_LIST_ITEM", visible_lines("1.").issues)
        plain = "2026. 12. 7. 공고, 직전 학기 평점 3.5 이상"
        self.assertEqual(
            [(x.kind, x.text) for x in visible_lines(plain).blocks], [("paragraph", plain)]
        )

    def test_hwpx_rows_marks_and_notes_stay_in_the_linked_document(self):
        data = pack(
            {
                "Contents/section0.xml": """<sec><p><t>1. 재학생</t></p><p><t>2. 휴학생</t></p>
          <tbl><tr><tc><cellAddr rowAddr="0" colAddr="0"/><cellSpan rowSpan="1" colSpan="2"/>
          <p><t>유형1</t></p></tc></tr></tbl><p><footNote><p><t>단, 지역 제한</t></p></footNote></p></sec>"""
            }
        )
        record = article("<a href='/f/guide.hwpx'>안내.hwpx</a>")
        src = parse_attachment(data, filename="guide.hwpx")
        result = extract_attachment(
            record.record, src, url=record.attachments[0].url, source=source()
        )
        self.assertTrue(result.identity_confirmed)
        view = result.document
        self.assertEqual(view.content_sha256, digest(data))
        self.assertEqual(view.notice_id, record.record.key)
        self.assertNotEqual(view.document_id, record.document.document_id)
        self.assertEqual([b.kind for b in view.blocks], ["item", "item", "table_row", "footnote"])
        self.assertEqual(
            (view.blocks[2].cells[0].address, view.blocks[2].cells[0].span), ("R1C1", "colSpan=2")
        )
        self.assertTrue(all(b.review for b in view.blocks[2:]))
        self.assertIn("section0", view.blocks[0].locator)
        other = extract_attachment(
            record.record, src, url="https://public.example.org/other", source=source()
        )
        self.assertIsNone(other.document)

    def test_word_automatic_numbering_is_unresolved_and_limits_are_visible(self):
        doc = parse_attachment(
            pack(
                {
                    "word/document.xml": "<document><p><pPr><numPr><ilvl val='1'/></numPr></pPr>"
                    "<r><t>명시 조건</t></r></p></document>"
                }
            ),
            filename="a.docx",
        )
        self.assertIn("OFFICE_NUMBERING_UNRESOLVED", doc.lines[0].structure_issues)
        many = visible_lines(*(f"문단 {i}" for i in range(520)))
        self.assertEqual(len(many.blocks), 512)
        self.assertIn("STRUCTURE_LIMIT", many.issues)
