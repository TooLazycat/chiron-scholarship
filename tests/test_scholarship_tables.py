import unittest

from chiron.collectors.attachments import parse_attachment
from chiron.collectors.extraction import extract_attachment, extract_detail
from tests.test_extraction import notice, pack, source


def linked(document):
    item = notice(title="학업 지원")
    result = extract_detail(
        item,
        "<article><h1>학업 지원</h1><a href='/f/notice.docx'>세부 안내.docx</a></article>",
        source=source(),
    )
    return extract_attachment(
        result.record, document, url=result.attachments[0].url, source=source()
    )


class LocatedOfficeTables(unittest.TestCase):
    def test_word_cross_row_heading_cannot_promote_next_program_to_notice(self):
        table = "<tbl><tr><tc><p><t>A 유형</t></p></tc><tc><p><t>지원 자격</t></p></tc></tr><tr><tc><p><t>B 유형</t></p></tc><tc><p><t>휴학생</t></p></tc></tr></tbl>"
        doc = parse_attachment(
            pack({"word/document.xml": "<doc>" + table + "</doc>"}), filename="공고.docx"
        )
        out = linked(doc)
        self.assertNotIn("eligibility", out.record.evidence)
        marker = out.record.evidence["attachment_table_review"]
        self.assertIn("table 1 row 1", marker.locator)
        self.assertEqual(marker.content_sha256, doc.content_sha256)
        self.assertFalse(out.record.requirements_complete)
        self.assertIn("ATTACHMENT_SCOPE_UNCONFIRMED", out.warnings)
        self.assertEqual(
            [(c.address, c.text) for c in doc.lines[1].cells],
            [("R2C1", "B 유형"), ("R2C2", "휴학생")],
        )

    def test_hwpx_embedded_table_and_merged_cell_retained_once(self):
        body = """<sec><p><run><t>근로 기회</t><tbl><tr><tc><cellAddr rowAddr="0" colAddr="0"/>
        <cellSpan rowSpan="1" colSpan="2"/><subList><p><run><t>교내 근로</t></run></p></subList>
        </tc></tr></tbl><footNote><p><t>단, 휴학생 제외</t></p></footNote></run></p></sec>"""
        doc = parse_attachment(pack({"Contents/section0.xml": body}), filename="사업.hwpx")
        self.assertEqual(
            [line.text for line in doc.lines], ["근로 기회", "교내 근로", "단, 휴학생 제외"]
        )
        self.assertEqual(doc.lines[1].cells[0].span, "colSpan=2")
        self.assertTrue(doc.lines[2].review)

    def test_excel_cells_include_coordinates_and_separate_merge_ranges(self):
        sheet = """<worksheet><row r="2"><c r="A2" t="inlineStr"><is><t>지원 자격</t></is></c>
        <c r="B2" t="inlineStr"><is><t>재학생</t></is></c></row></worksheet>"""

        def read(xml):
            return parse_attachment(pack({"xl/worksheets/sheet1.xml": xml}), filename="조건.xlsx")

        field = linked(read(sheet)).record.evidence["eligibility"]
        self.assertEqual(field.value, "재학생")
        self.assertIn("[A2,B2]", field.locator)
        sparse = linked(read(sheet.replace('r="B2"', 'r="D2"')))
        self.assertIn("ATTACHMENT_SCOPE_UNCONFIRMED", sparse.warnings)
        merged = read(
            sheet.replace("<row", '<mergeCells><mergeCell ref="B2:C2"/></mergeCells><row')
        )
        self.assertEqual(merged.lines[0].text, "B2:C2")
        self.assertNotIn("eligibility", linked(merged).record.evidence)


class LocatedHtmlTables(unittest.TestCase):
    def parse(self, rows):
        return extract_detail(
            notice(title="학업 지원"),
            "<article><h1>학업 지원</h1><table>" + rows + "</table></article>",
            source=source(),
        )

    def test_column_headings_do_not_cross_assign_values(self):
        out = self.parse(
            "<tr><th>지원 자격</th><th>지원 금액</th></tr><tr><td>휴학생</td><td>50만원</td></tr>"
        )
        self.assertNotIn("eligibility", out.record.evidence)
        self.assertNotIn("support_amount", out.record.evidence)
        self.assertFalse(out.record.requirements_complete)
        marker = out.record.evidence["detail_table_review"]
        self.assertIn("row 1", marker.locator)
        self.assertEqual((marker.status, len(marker.content_sha256)), ("PARTIAL", 64))

    def test_track_headings_and_captions_cannot_promote_a_program_amount(self):
        for caption in (True, False):
            heading = "<caption>특별전형에 한함</caption>" if caption else ""
            before = "" if caption else "<h3>프로그램 A</h3>"
            body = (
                "<article><h1>학업 지원</h1>"
                + before
                + "<table>"
                + heading
                + "<tr><th>지원 자격</th><td>휴학생</td></tr><tr><th>지원 금액</th><td>100만원</td></tr></table></article>"
            )
            fields = extract_detail(
                notice(title="학업 지원"), body, source=source()
            ).record.evidence
            self.assertNotIn("eligibility", fields)
            self.assertNotIn("support_amount", fields)
            self.assertTrue(
                any(
                    k.startswith("application_scope_") and k.endswith("_support_amount")
                    for k in fields
                )
            )

    def test_two_column_form_preserves_row_provenance(self):
        out = self.parse(
            "<tr><td>지원 자격</td><td>휴학생</td></tr><tr><td>신청 마감</td><td>2026-12-11</td></tr>"
        )
        fields = out.record.evidence
        self.assertEqual(
            (fields["eligibility"].value, fields["deadline_at"].value), ("휴학생", "2026-12-11")
        )
        self.assertTrue(fields["eligibility"].locator.endswith("row 1"))
        self.assertTrue(fields["deadline_at"].locator.endswith("row 2"))
