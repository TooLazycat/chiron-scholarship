"""Offline DOCX and PDF renderers for the same sequence of evidence-backed paragraphs."""

import functools
import hashlib
import io
import json
import os
import re
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile

from .core import ChironError

DEFAULT_STYLE = {"font_size_pt": 11, "margin_mm": 21, "accent_rgb": "263E55", "spacing_pt": 6}


def document_style(template=None):
    if isinstance(template, str | Path):
        path = Path(template)
        if path.stat().st_size > 5_000_000:
            raise ValueError("Document style template exceeds 5 MB")
        if path.suffix.lower() == ".json":
            template = json.loads(path.read_text("utf8"))
        elif path.suffix.lower() == ".docx":
            from docx import Document

            with ZipFile(path) as archive:
                if sum(i.file_size for i in archive.infolist()) > 20_000_000:
                    raise ValueError("Expanded style template exceeds 20 MB")
            document = Document(path)
            normal = document.styles["Normal"]
            template = {"margin_mm": round(document.sections[0].left_margin.mm)}
            if normal.font.size is not None:
                template["font_size_pt"] = normal.font.size.pt
            if normal.paragraph_format.space_after is not None:
                template["spacing_pt"] = normal.paragraph_format.space_after.pt
            color = document.styles["Title"].font.color.rgb
            if color is not None:
                template["accent_rgb"] = str(color)
        else:
            raise ValueError("Use a JSON or DOCX style template")
    if template is None:
        template = {}
    if not isinstance(template, dict) or set(template) - DEFAULT_STYLE.keys():
        raise ValueError("Unknown document template option")
    style = DEFAULT_STYLE | template
    for key, low, high in (("font_size_pt", 8, 16), ("margin_mm", 12, 35), ("spacing_pt", 0, 16)):
        if type(style[key]) not in (int, float) or not low <= style[key] <= high:
            raise ValueError(f"Invalid {key} in document template")
    if not isinstance(style["accent_rgb"], str) or not re.fullmatch(
        "[0-9a-fA-F]{6}", style["accent_rgb"]
    ):
        raise ValueError("Invalid accent color")
    return style


def require_renderers():
    try:
        import docx  # noqa: F401
        import pypdf  # noqa: F401
        import reportlab  # noqa: F401
    except ImportError as exc:
        raise ChironError(
            "DOCUMENT_RENDERERS_REQUIRED",
            "Install project-chiron[application-documents] to export documents",
        ) from exc


@functools.lru_cache(maxsize=12)
def _font(path: str, fingerprint):
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    alias = "Chiron" + hashlib.sha256(f"{path}:{fingerprint}".encode()).hexdigest()[:16]
    registered = TTFont(alias, path)
    pdfmetrics.registerFont(registered)
    family = registered.face.familyName
    return (
        alias,
        family.decode("utf8") if isinstance(family, bytes) else family,
        registered.face.charToGlyph,
    )


class ApplicationFontUnavailable(ValueError):
    """No installed embeddable font can draw all of the user's text."""


def select_font(blocks, font_path=None):
    import reportlab
    from reportlab.pdfbase.ttfonts import TTFError

    required = {
        ord(c)
        for rows in blocks.values()
        for _, content in rows
        for c in content
        if not c.isspace()
    }
    font_path = font_path or os.environ.get("CHIRON_APPLICATION_FONT")
    candidates = (
        [Path(font_path)]
        if font_path
        else [
            Path("/System/Library/Fonts/Supplemental/AppleGothic.ttf"),
            Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/malgun.ttf",
            Path("/usr/share/fonts/truetype/nanum/NanumGothic.ttf"),
            Path("/usr/share/fonts/truetype/nanum/NanumBarunGothic.ttf"),
            Path(reportlab.__file__).parent / "fonts/Vera.ttf",
        ]
    )
    for path in candidates:
        if path.is_file():
            try:
                stat = path.stat()
                alias, family, glyphs = _font(str(path.resolve()), (stat.st_size, stat.st_mtime_ns))
                if all(glyphs.get(c) for c in required):
                    return alias, family
            except (TTFError, OSError, ValueError):
                continue
    raise ApplicationFontUnavailable(
        "Select a local embeddable TrueType font covering every document character"
    )


# Preserve the original paragraph sequence for evidence verification. Only short
# structured records use columns; long descriptions and essay answers flow across pages.
_TABLE_FIELDS = {
    "resume": {
        "성명",
        "이메일",
        "연락처",
        "활동 기간",
        "담당 역할",
        "수행 내용",
        "개인 성과",
        "확인한 역량",
        "수상",
        "보유 자격증",
    },
    "experience": {"활동 기간", "배경", "과제", "담당 역할", "수행 내용", "개인 성과", "팀 성과"},
    "portfolio": {"프로젝트", "활동 기간", "담당 역할", "개인 성과", "팀 성과", "확인한 역량"},
}


def _layout(rows, kind):
    fields = _TABLE_FIELDS.get(kind, set())
    records = []
    for index, (level, content) in enumerate(rows):
        key, sep, value = content.partition(": ")
        if level == "body" and key in fields and sep and len(value) <= 240 and "\n" not in value:
            records.append((key + ":", value))
            continue
        if records:
            yield "table", records
            records = []
        if index == 1 and level == "body":
            level = "target"
        yield level, content
    if records:
        yield "table", records


def write_docx(path, rows, style, family):
    from docx import Document
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Mm(
        style["margin_mm"]
    )
    doc.core_properties.author = ""
    doc.core_properties.comments = ""
    doc.core_properties.title = rows[0][1]
    # Use semantic Word styles without the stock blue title underline.
    title_props = doc.styles["Title"]._element.get_or_add_pPr()
    border = title_props.find(qn("w:pBdr"))
    if border is not None:
        title_props.remove(border)
    accent = RGBColor.from_string(style["accent_rgb"])
    types = {"title": "Title", "heading": "Heading 1", "target": "Subtitle"}
    columns = (Mm(32), Mm(210 - 2 * style["margin_mm"] - 32))

    def write_line(paragraph, level, content):
        if level in types:
            paragraph.style = doc.styles[types[level]]
        pf = paragraph.paragraph_format
        pf.space_before = Pt(12 if level == "heading" else 0)
        pf.space_after = Pt(3 if level in {"title", "label", "value"} else style["spacing_pt"])
        extra = {"title": 12, "heading": 3, "label": -0.5}.get(level, 0)
        size = style["font_size_pt"] + extra
        pf.line_spacing = Pt(size * 1.48)
        pf.keep_with_next = level in {"title", "heading"}
        pf.keep_together = level in {"title", "heading", "target"}
        pf.widow_control = True
        run = paragraph.add_run(content)
        run.font.name = family
        run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), family)
        run.font.size = Pt(size)
        run.bold = level in {"title", "heading", "label"}
        run.italic = False
        run.font.color.rgb = accent if run.bold else RGBColor.from_string("242424")

    for level, content in _layout(rows, Path(path).stem):
        if level != "table":
            write_line(doc.add_paragraph(), level, content)
            continue
        table = doc.add_table(rows=0, cols=2)
        table.autofit = False
        for column, width in zip(table.columns, columns, strict=True):
            column.width = width
        margins = OxmlElement("w:tblCellMar")
        for edge, width in (("top", "28"), ("bottom", "28"), ("left", "0"), ("right", "65")):
            margin = OxmlElement(f"w:{edge}")
            margin.set(qn("w:type"), "dxa")
            margin.set(qn("w:w"), width)
            margins.append(margin)
        table._tbl.tblPr.append(margins)
        for key, value in content:
            row = table.add_row()
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for cell, width, role, text in zip(
                row.cells, columns, ("label", "value"), (key, value), strict=True
            ):
                cell.width = width
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
                write_line(cell.paragraphs[0], role, text)
    doc.save(path)


def write_pdf(path, rows, style, alias):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        BaseDocTemplate,
        Frame,
        PageTemplate,
        Paragraph,
        Table,
        TableStyle,
    )

    margin = style["margin_mm"] * mm
    pdf = BaseDocTemplate(str(path), pagesize=A4, title=rows[0][1], author="")
    width = A4[0] - 2 * margin
    frame = Frame(
        margin,
        margin,
        width,
        A4[1] - 2 * margin,
        leftPadding=0,
        rightPadding=0,
        topPadding=0,
        bottomPadding=0,
    )
    pdf.addPageTemplates(PageTemplate("application", frames=[frame]))
    styles = {}
    for level, extra in (
        ("title", 12),
        ("heading", 3),
        ("target", 0),
        ("body", 0),
        ("label", -0.5),
        ("value", 0),
    ):
        size = style["font_size_pt"] + extra
        styles[level] = ParagraphStyle(
            level,
            fontName=alias,
            fontSize=size,
            leading=size * 1.45,
            textColor=HexColor(
                "#" + style["accent_rgb"] if level in {"title", "heading", "label"} else "#242424"
            ),
            spaceBefore=12 if level == "heading" else 0,
            spaceAfter=3 if level in {"title", "value", "label"} else style["spacing_pt"],
            keepWithNext=level in {"title", "heading"},
            wordWrap="CJK",
        )

    def paragraph(content, level):
        return Paragraph(escape(content).replace("\n", "<br/>"), styles[level])

    story = []
    for level, content in _layout(rows, Path(path).stem):
        if level != "table":
            story.append(paragraph(content, level))
            continue
        cells = [[paragraph(k, "label"), paragraph(v, "value")] for k, v in content]
        table = Table(cells, colWidths=[32 * mm, width - 32 * mm], hAlign="LEFT")
        table.setStyle(
            TableStyle(
                [
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ]
            )
        )
        story.append(table)
    pdf.build(story)


def readback(path, *, data=None):
    source = io.BytesIO(data) if data is not None else path
    if path.suffix == ".docx":
        from docx import Document
        from docx.table import Table

        lines = []
        for item in Document(source).iter_inner_content():
            if isinstance(item, Table):
                lines.extend(cell.text for row in item.rows for cell in row.cells)
            else:
                lines.append(item.text)
        return "\n".join(lines)
    from pypdf import PdfReader

    return "\n".join(page.extract_text() for page in PdfReader(source, strict=True).pages)
