"""Original-source addresses for merged tables; these fixtures contain no user records."""

import unittest

from chiron.collectors.attachments import parse_attachment

from .test_document_structure_rc6 import article
from .test_extraction import pack


def html_rows(body):
    result = article("<table>" + body + "</table>")
    return [row for row in result.document.blocks if row.kind == "table_row"]


def office_rows(xml, hwpx=False):
    path, ext = ("Contents/section0.xml", "hwpx") if hwpx else ("word/document.xml", "docx")
    doc = parse_attachment(
        pack({path: "<doc><tbl>" + xml + "</tbl></doc>"}), filename="table." + ext
    )
    return list(doc.lines)


def addresses(rows):
    return [[cell.address for cell in row.cells] for row in rows]


CASES = {
    "html_plain": (html_rows, "<tr><td>지역</td><td>서울</td></tr>", [["R1C1", "R1C2"]]),
    "html_row_and_col_span": (
        html_rows,
        '<tr><td rowspan="2">공통</td><td colspan="2">지원</td><td>기타</td></tr>'
        "<tr><td>금액</td><td>50만원</td><td>마감</td></tr>",
        [["R1C1", "R1C2", "R1C4"], ["R2C2", "R2C3", "R2C4"]],
    ),
    "html_group_end": (
        html_rows,
        '<tbody><tr><td rowspan="0">공통</td><td>보조</td></tr><tr><td>지원</td></tr></tbody>'
        "<tbody><tr><td>새 항목</td><td>기간</td></tr></tbody>",
        [["R1C1", "R1C2"], ["R2C2"], ["R3C1", "R3C2"]],
    ),
    "html_ambiguous_overlap": (
        html_rows,
        '<tr><td>구분</td><td rowspan="2">공통</td></tr><tr><td colspan="2">비고</td></tr>',
        [["row 1 source cell 1", "row 1 source cell 2"], ["row 2 source cell 1"]],
    ),
    "html_invalid_span": (
        html_rows,
        '<tr><td colspan="2,rows=3">모호</td><td>내용</td></tr>',
        [["row 1 source cell 1", "row 1 source cell 2"]],
    ),
    "docx_grid_before_and_span": (
        office_rows,
        '<tr><trPr><gridBefore val="2"/></trPr><tc><tcPr><gridSpan val="3"/></tcPr>'
        "<p><t>통합</t></p></tc><tc><p><t>예외</t></p></tc></tr>",
        [["R1C3", "R1C6"]],
    ),
    "docx_malformed_width": (
        office_rows,
        '<tr><tc><tcPr><gridSpan val="-1"/></tcPr><p><t>미상</t></p></tc>'
        "<tc><p><t>근거</t></p></tc></tr>",
        [["R1C1", "row 1 source cell 2"]],
    ),
}


class DocumentCoordinates(unittest.TestCase):
    def test_source_geometry(self):
        for name, (reader, body, expected) in CASES.items():
            with self.subTest(name=name):
                rows = reader(body)
                self.assertEqual(addresses(rows), expected)
                if name.startswith("html_") and name != "html_plain":
                    self.assertTrue(all(row.review for row in rows))

    def test_explicit_hwpx_addresses_and_word_vertical_continuations(self):
        hwpx = (
            '<tr><tc><cellAddr rowAddr="2" colAddr="3"/><cellSpan colSpan="2"/>'
            "<p><t>기준</t></p></tc></tr>"
        )
        self.assertEqual(addresses(office_rows(hwpx, hwpx=True)), [["R3C4"]])
        xml = (
            '<tr><tc><tcPr><vMerge val="restart"/><gridSpan val="2"/></tcPr>'
            '<p><t>공통</t></p></tc></tr><tr><tc><tcPr><vMerge/><gridSpan val="2"/></tcPr>'
            "</tc><tc><p><t>예외</t></p></tc></tr>"
        )
        rows = office_rows(xml)
        self.assertEqual(addresses(rows), [["R1C1"], ["R2C1", "R2C3"]])
        self.assertEqual(rows[1].cells[0].text, "")
