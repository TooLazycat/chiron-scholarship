"""Document-local visible spans. List numbering expresses order, never eligibility logic."""

from __future__ import annotations

import re
from dataclasses import dataclass
from itertools import islice

from ..core import digest
from .office_rows import DocumentLine, TableCell

# Match source glyphs before Unicode compatibility normalization (① would become 1).
_CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
_KOREAN = "가나다라마바사아자차카타파하"
_MARKER = re.compile(
    rf"([{_CIRCLED}])|(?<![^\s:：])(?:([1-9][0-9]{{0,2}})([.)])|([{_KOREAN}])([.)])|([•●○▪◦‣◆◇■□·*\-]))(?=\s|$)"
)
_DOTTED_DATE = re.compile(
    r"(?<!\d)(?:19|20)\d{2}\s*\.\s*(?:1[0-2]|0?[1-9])\s*\.\s*(?:3[01]|[12]\d|0?[1-9])\.?"
)
# A month-day date whose year was wrapped onto the previous line ("~\n11. 4.(수)").
_SHORT_DATE = re.compile(
    r"(?<![\d.])(?:1[0-2]|0?[1-9])\s*\.\s*(?:3[01]|[12]\d|0?[1-9])\s*\.?\s*(?=\([월화수목금토일]\))"
)
# Match a decorative glyph only when a second, unambiguous ordinal follows.
_DECORATION = re.compile(
    r"^\s*[□■◆◇○●•▪]\s+(?=(?:[1-9][0-9]{0,2}[.)]|[가나다라마바사아자차카타파하][.)]|[①-⑳])\s)"
)
_NOTE = re.compile(
    r"^\s*(?:※|각주\s*[:：\d]|주\s*[)）]|\[주\s*\d+\]|"
    r"\*\s*(?:참고|주의)\s*[:：]|"
    r"\*\s*(?:기타\s*)?(?:자세한|상세한|세부)\s*(?:사항|내용)은?\s*"
    r"첨부(?:자료|파일|문서).{0,24}(?:확인|참고))"
)
_MAX_LINES, _MAX_BLOCKS, _MAX_CHARS, _MAX_DEPTH = 4000, 512, 180_000, 8


@dataclass(frozen=True, slots=True)
class DocumentBlock:
    id: str
    kind: str
    text: str
    value: str
    locator: str
    marker: str = ""
    ordinal: int | None = None
    group: str | None = None
    depth: int = 0
    parent: str | None = None
    table: str = ""
    cells: tuple[TableCell, ...] = ()
    review: bool = False
    heading_level: int = 0
    ordered: bool | None = None


@dataclass(frozen=True, slots=True)
class DocumentView:
    notice_id: str
    document_id: str
    url: str
    content_sha256: str
    title: str
    blocks: tuple[DocumentBlock, ...]
    issues: tuple[str, ...]
    attachments: tuple[str, ...]


def _marker(match):
    """Return marker family and explicit ordinal, if present."""
    circled, numeric, suffix, letter, letter_suffix, bullet = match.groups()
    if circled:
        return "circled", _CIRCLED.index(circled) + 1
    if numeric:
        return "numeric" + suffix, int(numeric)
    if letter:
        return "letter" + letter_suffix, _KOREAN.index(letter) + 1
    return bullet, None


def _spans(raw):
    # A Korean calendar range can contain several period-delimited integers. The
    # length-preserving mask is used only for recognizing labels, never for quoting.
    surface = _DOTTED_DATE.sub(lambda m: " " * len(m[0]), raw)
    surface = _SHORT_DATE.sub(lambda m: " " * len(m[0]), surface)
    decoration = _DECORATION.match(raw)
    if decoration:
        surface = " " * decoration.end() + surface[decoration.end() :]
    matches = list(islice(_MARKER.finditer(surface), _MAX_BLOCKS + 1))
    if not matches:
        return [(0, len(raw), None)]
    first = matches[0]
    # A lone marker buried in prose may be a cross-reference or punctuation.
    # Keep the whole line available so downstream parsing can defer.
    decorated = decoration is not None and decoration.end() == first.start()
    prefix = bool(raw[: first.start()].strip()) and not decorated
    if len(matches) == 1 and prefix:
        return [(0, len(raw), None)]
    spans = [(0, first.start(), None)] if prefix else []
    spans.extend(
        (
            0 if decorated and i == 0 else m.start(),
            matches[i + 1].start() if i + 1 < len(matches) else len(raw),
            m,
        )
        for i, m in enumerate(matches)
    )
    return spans


@dataclass(slots=True)
class _TextLevel:
    indent: int
    family: str
    group: str
    ordinal: int
    last: str


def _resume(suspended, indent, family, explicit):
    """Return the interrupted levels that the next marker continues, or none."""
    for n in range(len(suspended) - 1, -1, -1):
        level = suspended[n]
        if level.indent != indent or level.family != family:
            continue
        if explicit == level.ordinal + 1:
            return suspended[: n + 1]
        return []
    return []


def document_view(
    lines: list[DocumentLine] | tuple[DocumentLine, ...],
    *,
    notice_id: str,
    url: str,
    content_sha256: str,
    title: str,
    attachments=(),
) -> DocumentView:
    """Return a bounded view of the already selected article or parsed attachment.

    Offsets count Unicode code points in a visible input line, not bytes in the HTML.
    Links are inert references. Consumers must reject positive coverage on any issue.
    """
    blocks = []
    issues = set()
    levels: list[_TextLevel] = []
    # Levels interrupted by an unmarked paragraph or a ※ note. Plain-text notices
    # often place a sentence between "다." and "라."; resuming the interrupted
    # list keeps the ordinal check instead of starting a list at "라.".
    suspended: list[_TextLevel] = []
    html_items: dict[int, str] = {}
    ordinals: dict[int, int] = {}
    chars = 0
    for i, line in enumerate(lines, 1):
        raw = line.raw_text if line.raw_text is not None else line.text
        chars += len(raw)
        if i > _MAX_LINES or chars > _MAX_CHARS:
            issues.add("STRUCTURE_LIMIT")
            break
        issues.update(line.structure_issues)
        footnote = bool(_NOTE.match(raw) or ("note" in line.locator.casefold() and line.review))
        structural = bool(line.table or line.list_path or line.heading_level or footnote)
        parts = [(0, len(raw), None)] if structural else _spans(raw)
        indentation = raw[: len(raw) - len(raw.lstrip())].expandtabs(4)
        for start, end, token in parts:
            if len(blocks) >= _MAX_BLOCKS:
                issues.add("STRUCTURE_LIMIT")
                break
            segment = raw[start:end]
            start += len(segment) - len(segment.lstrip())
            text = segment.strip()
            if not text:
                continue
            bid = f"b{len(blocks) + 1}"
            locator = f"{line.locator}, block {i}, chars {start}:{start + len(text)}"
            if len(locator) > 160:
                issues.add("LOCATOR_LIMIT")
            ordered = None
            kind = "heading" if line.heading_level else "paragraph"
            value, marker, group, parent, ordinal, depth = text, "", None, None, None, 0
            if line.table:
                suspended.clear()
                levels.clear()
                kind = "table_row"
            elif footnote:
                if levels:
                    suspended = list(levels)
                levels.clear()
                kind = "footnote"
            elif line.list_path:
                suspended.clear()
                levels.clear()
                kind = "item"
                pos = line.list_path[-1]
                depth = len(line.list_path) - 1
                parent = html_items.get(line.list_path[-2].item) if depth else None
                group = f"html-list-{pos.container}"
                ordinal, ordered = pos.ordinal, pos.ordered
                if pos.item in html_items:
                    issues.add("LIST_ITEM_MULTIPLE_SPANS")
                else:
                    if (depth and parent is None) or ordinal != ordinals.get(pos.container, 0) + 1:
                        issues.add("LIST_SEQUENCE_UNCONFIRMED")
                    ordinals[pos.container] = ordinal
                    html_items[pos.item] = bid
            elif line.heading_level:
                levels.clear()
                suspended.clear()
            elif token:
                kind, marker = "item", token.group()
                value = raw[token.end() : end].strip()
                if not value:
                    issues.add("EMPTY_LIST_ITEM")
                family, explicit = _marker(token)
                ordered = explicit is not None
                indent = len(indentation)
                if not levels and suspended:
                    levels = _resume(suspended, indent, family, explicit)
                suspended = []
                if (
                    levels
                    and indent < levels[-1].indent
                    and all(level.indent != indent for level in levels)
                ):
                    issues.add("LIST_INDENT_UNCONFIRMED")
                while levels and indent < levels[-1].indent:
                    levels.pop()
                if levels and indent == levels[-1].indent and levels[-1].family != family:
                    # Text without indentation keeps the outline only in the marker
                    # family (1. > 가. > 1) > -). Return to an ancestor of the same
                    # family, or open a child list when the new family starts at 1.
                    ancestor = next(
                        (
                            i
                            for i in reversed(range(len(levels)))
                            if levels[i].indent == indent and levels[i].family == family
                        ),
                        None,
                    )
                    parent_is_ordered = levels[-1].family.startswith(
                        ("numeric", "letter", "circled")
                    )
                    if explicit is None and parent_is_ordered:
                        levels.append(_TextLevel(indent, family, f"text-list-{bid}", 0, ""))
                    elif ancestor is not None:
                        del levels[ancestor + 1 :]
                    elif explicit == 1:
                        if (
                            len(levels) == 1
                            and not parent_is_ordered
                            and value.endswith((":", "："))
                        ):
                            # An explicitly introduced numbered section starts after a
                            # bullet preamble. Its children belong to the new section.
                            levels.clear()
                        elif parent_is_ordered:
                            levels.append(_TextLevel(indent, family, f"text-list-{bid}", 0, ""))
                if not levels or indent > levels[-1].indent:
                    levels.append(_TextLevel(indent, family, f"text-list-{bid}", 0, ""))
                level = levels[-1]
                if level.family != family:
                    issues.add("LIST_MARKER_SCOPE_UNCLEAR")
                group, depth = level.group, len(levels) - 1
                parent = levels[-2].last if depth else None
                ordinal = explicit if explicit is not None else level.ordinal + 1
                if ordinal != level.ordinal + 1:
                    issues.add("LIST_SEQUENCE_UNCONFIRMED")
                level.ordinal, level.last = ordinal, bid
            else:
                if levels:
                    suspended = list(levels)
                levels.clear()
            if depth >= _MAX_DEPTH:
                issues.add("STRUCTURE_DEPTH_LIMIT")
            blocks.append(
                DocumentBlock(
                    bid,
                    kind,
                    text,
                    value,
                    locator,
                    marker,
                    ordinal,
                    group,
                    depth,
                    parent,
                    line.table,
                    line.cells,
                    line.review or bool(line.table and any(c.span for c in line.cells)),
                    line.heading_level,
                    ordered,
                )
            )
        if "STRUCTURE_LIMIT" in issues:
            break
    if not blocks:
        issues.add("EMPTY_DOCUMENT")
    return DocumentView(
        notice_id,
        digest(notice_id + "\n" + url),
        url,
        content_sha256,
        title,
        tuple(blocks),
        tuple(sorted(issues)),
        tuple(link.url if hasattr(link, "url") else link for link in attachments),
    )
