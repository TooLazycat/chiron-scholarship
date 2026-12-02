"""An HWPX cell, its note and a note in a nested table have distinct public coordinates."""

import io
import unittest
import zipfile

from chiron.collectors.attachments import parse_attachment
from chiron.collectors.extraction import extract_attachment, extract_detail

from .support import notice, source


def authored_hwpx():
    def paragraph(text):
        return f"<p><run><t>{text}</t></run></p>"

    def cell(col, content):
        return f'<tc><cellAddr rowAddr="0" colAddr="{col}"/><subList>{content}</subList></tc>'

    def note(words, kind):
        # Runs within the same word must remain contiguous.
        return f"<{kind}><subList><p>{''.join(f'<run><t>{w}</t></run>' for w in words)}</p></subList></{kind}>"

    inner = (
        "<tbl><tr>" + cell(0, paragraph("유형 B") + note(["끝", "주"], "endNote")) + "</tr></tbl>"
    )
    outer = (
        "<tbl><tr>"
        + cell(0, paragraph("지원 자격"))
        + cell(1, paragraph("재학생") + note(["휴학", "생 제외"], "footNote") + inner)
        + "</tr></tbl>"
    )
    parts = {
        "Contents/section0.xml": "<sec>"
        + outer
        + paragraph("본문")
        + note(["다른 각주"], "footNote")
        + "</sec>",
        "Contents/section1.xml": "<sec>" + paragraph("다음 구역") + "</sec>",
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as target:
        for name, xml in parts.items():
            target.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), xml.encode())
    return buf.getvalue()


class OfficeCellNotesTests(unittest.TestCase):
    def test_nested_table_note_has_own_citation_and_cannot_grant_eligibility(self):
        detail = extract_detail(
            notice(title="학업 지원"),
            "<article><h1>학업 지원</h1><a href='/files/guide.hwpx'>세부 안내.hwpx</a></article>",
            source=source(),
        )
        doc = parse_attachment(authored_hwpx(), filename="guide.hwpx")
        linked = extract_attachment(
            detail.record, doc, url=detail.attachments[0].url, source=source()
        )
        self.assertTrue(linked.identity_confirmed)
        blocks = linked.document.blocks
        self.assertEqual(
            [[c.text for c in b.cells] for b in blocks if b.cells],
            [["지원 자격", "재학생"], ["유형 B"]],
        )
        notes = [b for b in blocks if b.kind == "footnote"]
        self.assertEqual([b.text for b in notes], ["휴학생 제외", "끝주", "다른 각주"])
        self.assertIn("section0.xml table 1 R1C2 footNote 1", notes[0].locator)
        self.assertIn("section0.xml table 2 R1C1 endNote 2", notes[1].locator)
        self.assertTrue(all(b.review for b in blocks if b.kind in {"footnote", "table_row"}))
        self.assertIn("section1.xml", blocks[-1].locator)
        self.assertNotIn("eligibility", linked.record.evidence)
        self.assertFalse(linked.record.requirements_complete)
