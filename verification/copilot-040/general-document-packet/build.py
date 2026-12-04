"""Build editable Word documents and searchable PDFs from source.json."""

import json
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape

from docx import Document
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate

ROOT = Path(__file__).resolve().parent
FONT = os.environ.get("APPLICATION_FONT", "/System/Library/Fonts/Supplemental/AppleGothic.ttf")
FONT_NAME = os.environ.get("APPLICATION_FONT_NAME", "AppleGothic")
DATA = json.loads((ROOT / "source.json").read_text(encoding="utf-8"))
pdfmetrics.registerFont(TTFont("Application", FONT))
# font size, leading, space before, space after, color, bold
STYLES = {
    "title": (26, 35, 0, 8, "172E4E", True),
    "target": (13, 21, 0, 1, "12645D", True),
    "name": (10, 17, 0, 15, "4D596B", False),
    "heading": (12, 20, 9, 4, "173B5C", True),
    "body": (10.5, 18.2, 0, 5, "252F3B", False),
}


def paragraph_style(index, line, kind):
    if index < 3:
        return ("title", "target", "name")[index]
    if kind == "cover_letter":
        return "heading" if index in (3, 5) else "body"
    return "body" if line.endswith(".") else "heading"


def build(target, kind, lines):
    word = Document()
    section = word.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = section.bottom_margin = Mm(21)
    section.left_margin = section.right_margin = Mm(25)
    word.core_properties.author = "합성 지원자"
    word.core_properties.title = " · ".join(lines[:2])
    story = []
    for index, line in enumerate(lines):
        style = paragraph_style(index, line, kind)
        size, leading, before, after, color, bold = STYLES[style]
        para = word.add_paragraph()
        fmt = para.paragraph_format
        fmt.space_before, fmt.space_after = Pt(before), Pt(after)
        fmt.line_spacing = Pt(leading)
        fmt.keep_with_next = style in {"heading", "title", "target"}
        run = para.add_run(line)
        run.font.name, run.font.size, run.bold = FONT_NAME, Pt(size), bold
        run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), FONT_NAME)
        run.font.color.rgb = RGBColor.from_string(color)
        pdf_style = ParagraphStyle(
            style,
            fontName="Application",
            fontSize=size,
            leading=leading,
            spaceBefore=before,
            spaceAfter=after,
            textColor=colors.HexColor("#" + color),
            alignment=TA_LEFT,
            wordWrap="CJK",
            keepWithNext=fmt.keep_with_next,
        )
        story.append(Paragraph(escape(line), pdf_style))
    docx_path = target / f"{kind}.docx"
    pdf_path = target / f"{kind}.pdf"
    word.save(docx_path)
    pdf = SimpleDocTemplate(
        str(pdf_path),
        pagesize=A4,
        leftMargin=25 * mm,
        rightMargin=25 * mm,
        topMargin=21 * mm,
        bottomMargin=21 * mm,
        title=word.core_properties.title,
        author="합성 지원자",
    )
    pdf.build(story)
    assert [p.text for p in Document(docx_path).paragraphs] == lines
    pages = PdfReader(pdf_path).pages
    assert len(pages) == 1, pdf_path

    def compact(s):
        return re.sub(r"\s+", "", s)

    assert compact(pages[0].extract_text()) == compact("".join(lines)), pdf_path


if __name__ == "__main__":
    for employer, documents in DATA["tasks"].items():
        dest = ROOT / employer
        dest.mkdir(exist_ok=True)
        for kind, lines in documents.items():
            build(dest, kind, lines)
        answers = documents["cover_letter"]
        chars, byte_count = len(answers[4]), len(answers[6].encode("utf-8"))
        assert chars <= 500 and byte_count <= 1500
        print(
            f"{employer}: 4 DOCX + 4 single-page PDF, source text verified; answers {chars} characters and {byte_count} bytes."
        )
