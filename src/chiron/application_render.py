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
    raise ValueError("Select a local embeddable TrueType font covering every document character")


def write_docx(path, rows, style, family):
    from docx import Document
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
    accent = RGBColor.from_string(style["accent_rgb"])
    for level, content in rows:
        paragraph = doc.add_paragraph()
        paragraph.paragraph_format.space_before = Pt(9 if level == "heading" else 0)
        paragraph.paragraph_format.space_after = Pt(style["spacing_pt"])
        paragraph.paragraph_format.keep_with_next = level in {"title", "heading"}
        run = paragraph.add_run(content)
        run.font.name = family
        run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), family)
        run.font.size = Pt(style["font_size_pt"] + {"title": 9, "heading": 2}.get(level, 0))
        run.bold = level in {"title", "heading"}
        if run.bold:
            run.font.color.rgb = accent
    doc.save(path)


def write_pdf(path, rows, style, alias):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate

    margin = style["margin_mm"] * mm
    pdf = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=margin,
        title=rows[0][1],
        author="",
    )
    styles = {}
    for level, extra in (("title", 9), ("heading", 2), ("body", 0)):
        size = style["font_size_pt"] + extra
        styles[level] = ParagraphStyle(
            level,
            fontName=alias,
            fontSize=size,
            leading=size * 1.48,
            alignment=TA_LEFT,
            textColor=HexColor("#" + style["accent_rgb"] if extra else "#202124"),
            spaceBefore=9 if level == "heading" else 0,
            spaceAfter=style["spacing_pt"],
            keepWithNext=extra > 0,
            wordWrap="CJK",
        )
    paragraphs = [
        Paragraph(escape(content).replace("\n", "<br/>"), styles[level]) for level, content in rows
    ]
    pdf.build(paragraphs)


def readback(path, *, data=None):
    source = io.BytesIO(data) if data is not None else path
    if path.suffix == ".docx":
        from docx import Document

        return "\n".join(p.text for p in Document(source).paragraphs)
    from pypdf import PdfReader

    return "\n".join(page.extract_text() for page in PdfReader(source, strict=True).pages)
