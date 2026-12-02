"""Keep visible office table rows and physical cells together for evidence review."""

import re
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TableCell:
    address: str
    text: str
    span: str = ""


@dataclass(frozen=True, slots=True)
class ListPosition:
    container: int
    item: int
    ordinal: int
    ordered: bool


@dataclass(frozen=True, slots=True)
class DocumentLine:
    locator: str
    text: str
    table: str = ""
    cells: tuple[TableCell, ...] = ()
    review: bool = False
    # Keep original visible text for quotations and indentation; legacy field parsers use text.
    raw_text: str | None = None
    list_path: tuple[ListPosition, ...] = ()
    heading_level: int = 0
    structure_issues: tuple[str, ...] = ()


def _visible_text(node, nested=None):
    if nested is not None and node.tag in {"tbl", "footNote", "endNote"}:
        nested.append(node)
    elif node.tag == "t":
        yield node.text or ""
    else:
        for child in node:
            yield from _visible_text(child, nested)
            if child.tag == "p":
                yield " "


def _word_grid_number(tag, default, minimum):
    if tag is None:
        return default
    value = tag.get("val", "")
    if re.fullmatch(r"[0-9]{1,5}", value) and int(value) >= minimum:
        return int(value)
    return None


def word_lines(root, part, fail):
    paragraph_count = table_count = note_count = 0

    def note_line(note, anchor):
        nonlocal note_count
        note_count += 1
        text = "".join(_visible_text(note))
        return DocumentLine(f"{anchor} {note.tag} {note_count}", text, review=True)

    def table_rows(table):
        nonlocal table_count
        table_count += 1
        name = f"{part} table {table_count}"
        caption = table.find("./tblPr/tblCaption")
        if caption is not None and caption.get("val"):
            yield DocumentLine(f"{name} caption", caption.get("val"), name, review=True)
        for r, row in enumerate(table.findall("tr"), 1):
            cells, embedded = [], []
            skipped = _word_grid_number(row.find("trPr/gridBefore"), 0, 0)
            column = skipped + 1 if skipped is not None else None
            for c, cell in enumerate(row.findall("tc"), 1):
                address = f"R{r}C{c}"
                if part.startswith("word/"):
                    address = f"row {r} source cell {c}" if column is None else f"R{r}C{column}"
                    width = _word_grid_number(cell.find("tcPr/gridSpan"), 1, 1)
                    column = column + width if column is not None and width is not None else None
                addr = cell.find("cellAddr")
                if addr is not None:
                    if not all(
                        re.fullmatch(r"[0-9]{1,5}", addr.get(k, "")) for k in ("rowAddr", "colAddr")
                    ):
                        raise fail("ATTACHMENT_INVALID")
                    address = f"R{int(addr.get('rowAddr')) + 1}C{int(addr.get('colAddr')) + 1}"
                spans = []
                for attr in ("gridSpan", "vMerge", "hMerge"):
                    tag = cell.find(f"tcPr/{attr}")
                    if tag is not None:
                        spans.append(f"{attr}={tag.get('val', 'continue')}")
                span = cell.find("cellSpan")
                if span is not None:
                    spans.extend(
                        f"{k}={span.get(k)}"
                        for k in ("rowSpan", "colSpan")
                        if span.get(k, "1") != "1"
                    )

                nested = []
                value = " ".join("".join(_visible_text(cell, nested)).split())
                embedded.extend((address, item) for item in nested)
                cells.append(TableCell(address, value, ",".join(spans)))
            yield DocumentLine(
                f"{name} row {r}",
                " ".join(cell.text for cell in cells),
                name,
                tuple(cells),
                bool(embedded)
                or row.find("./trPr/gridBefore") is not None
                or any(
                    el.tag in {"footNote", "endNote", "footnoteReference", "endnoteReference"}
                    for el in row.iter()
                ),
            )
            for address, item in embedded:
                if item.tag == "tbl":
                    yield from table_rows(item)
                else:
                    yield note_line(item, f"{name} {address}")

    def walk(node, buf=None, locator="", *, heading=0, issues=()):
        nonlocal paragraph_count
        if node.tag in {"tbl", "p", "footNote", "endNote"}:
            if buf:
                yield DocumentLine(
                    locator, "".join(buf), heading_level=heading, structure_issues=issues
                )
                buf.clear()
            if node.tag == "tbl":
                yield from table_rows(node)
                return
            if node.tag in {"footNote", "endNote"}:
                yield note_line(node, locator or part)
                return
            paragraph_count += 1
            locator, buf = f"{part} p{paragraph_count}", []
            outline = node.find("./pPr/outlineLvl")
            level = outline.get("val", "") if outline is not None else ""
            heading = int(level) + 1 if re.fullmatch(r"[0-8]", level) else 0
            # These labels depend on external numbering definitions. Do not synthesize
            # missing printed text or give several unnumbered paragraphs a fabricated order.
            auto = node.find("./pPr/numPr") is not None or node.find("./run/autoNum") is not None
            issues = ("OFFICE_NUMBERING_UNRESOLVED",) if auto else ()
            for child in node:
                yield from walk(child, buf, locator, heading=heading, issues=issues)
            if buf:
                yield DocumentLine(
                    locator, "".join(buf), heading_level=heading, structure_issues=issues
                )
            return
        if node.tag == "t" and buf is not None:
            buf.append(node.text or "")
        else:
            for child in node:
                yield from walk(child, buf, locator, heading=heading, issues=issues)

    yield from walk(root)


def sheet_lines(sheet, name, shared, fail, text_limit):
    merges = tuple(node.get("ref", "") for node in sheet.iter("mergeCell"))
    if merges:
        if any(
            not re.fullmatch(r"[A-Z]{1,3}[1-9]\d{0,6}:[A-Z]{1,3}[1-9]\d{0,6}", ref)
            for ref in merges
        ):
            raise fail("ATTACHMENT_INVALID")
        yield DocumentLine(f"{name} merged ranges", " ".join(merges), name, review=True)
    for idx, row in enumerate(sheet.iter("row"), 1):
        number = row.get("r") or str(idx)
        if not re.fullmatch(r"[1-9][0-9]{0,6}", number):
            raise fail("ATTACHMENT_INVALID")
        cells, chars, uncertain = [], 0, False
        for position, cell in enumerate(row.findall("c"), 1):
            addr = cell.get("r")
            if addr is not None and not re.fullmatch(r"[A-Z]{1,3}" + number, addr):
                raise fail("ATTACHMENT_INVALID")
            if cell.find("f") is not None:
                uncertain = True
                continue
            value = cell.findtext("v", "")
            if cell.get("t") == "s":
                if not value.isdecimal() or len(value) > 6 or int(value) >= len(shared):
                    raise fail("ATTACHMENT_INVALID")
                value = shared[int(value)]
            elif cell.get("t") == "inlineStr":
                value = "".join(child.text or "" for child in cell.iter("t"))
            chars += len(value) + 1
            if chars > text_limit:
                raise fail("ATTACHMENT_LIMIT")
            cells.append(TableCell(addr or f"R{number}C{position}", value))
        yield DocumentLine(
            f"{name} row {number}", " ".join(c.text for c in cells), name, tuple(cells), uncertain
        )
