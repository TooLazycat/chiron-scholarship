"""Locate candidates in the captured document without asserting eligibility semantics."""

import re
import unicodedata

from ..core import digest, json_text
from ..section_requirements import _END, _WIDENING
from .eligibility_excerpts import candidate

# Match layout on a separate surface. All evidence uses the original block.
_PREFIX = re.compile(r"^[\s#>*_•●○◦▪□■◆◇❏❍※①-⑳-]*(?:(?:[0-9]{1,3}|[가-하])[.)]\s*)?")
_LABEL = re.compile(
    r"(?:(?:지원|신청|참여|선발|추천|수혜|모집)\s*(?:대상자?|자격|요건|조건)"
    r"|자격\s*(?:요건|기준|조건)|최소\s*자격|필수\s*요건)"
)
_BOUNDARY = re.compile(
    r"(?:(?:지원|신청|접수|등록|추천|선발|제출|모집|지급|심사)\s*(?:절차|방법|기간|기한|일정|인원|규모|금액|내용|서류|장소|기준)"
    r"|(?:제출|구비|필요|증빙)\s*서류|문의|담당자|유의\s*사항|참고\s*사항|붙임|첨부|장학\s*(?:금액|혜택))"
)
_CONTEXT = re.compile(
    r"제외|예외|면제|대신|부적격|제한|불가|정정|변경|연장|첨부|붙임|우대|선발\s*후"
)
_CELL = re.compile(r"대상자?|자격|지원자격|신청자격|자격기준|자격요건|지원대상")


def _surface(text):
    return _PREFIX.sub("", unicodedata.normalize("NFKC", text), count=1).replace("**", "").strip()


def _label(surface):
    # Allow a short program name before the label, but not prose about a label.
    name, sep, entry = surface.partition(":")
    match = _LABEL.search(name, 0, 60)
    if not match:
        return None
    prefix, tail = name[: match.start()].strip(), name[match.end() :].strip()
    if prefix and (
        len(prefix) > 32
        or re.search(r"[.!?]|(?:은|는|이|가|을|를|에서|해당)\s*$", prefix)
        or re.search(r"제외|우대|예외|제출|문의|확인", prefix)
    ):
        return None
    if tail and not re.fullmatch(
        r"(?:요건|및|신청\s*대상|지원\s*대상|제출\s*서류|\([^)]{1,30}\)|\s)+", tail
    ):
        if (
            not sep
            and name[match.end() :].startswith(" ")
            and not re.match(r"문의|확인|검토|증빙|발표|안내", tail)
        ):
            return tail
        return None
    return entry.strip()


def _columns(block):
    if block.cells:
        return [c.text for c in block.cells]
    if "|" in block.text:
        return block.text.strip("| ").split("|")
    return []


def _citation(block):
    return {"locator": block.locator, "quote": block.text}


def review_sections(doc, *, public_excerpt, limit):
    """Keep each line distinct. Group identifiers describe layout, never AND or OR."""
    segments, issues = [], set(doc.issues)
    if doc.issues:
        issues.add("LIST_STRUCTURE_UNRESOLVED")
    heading = table = None
    adverse_scope = False
    for block in doc.blocks:
        surface = _surface(block.text)
        cells = _columns(block)
        row = bool(cells)
        if table and (not row or block.table != table.table):
            table = None
        if row and any(_CELL.fullmatch("".join(c.split())) for c in cells):
            heading = None
            table = block
            continue
        if row and all(re.fullmatch(r"[-:\s]*", c) for c in cells):
            continue
        label = None if row else _label(surface)
        inline = candidate(block.text) if not row else None
        if label is not None:
            adverse_scope = bool(_CONTEXT.search(surface) or _WIDENING.search(surface))
            heading = block
            if not label:
                continue
        elif inline and inline[0] == "required":
            heading = block
        elif (
            block.heading_level
            or block.text.lstrip().startswith("#")
            or (heading and heading.group and block.group == heading.group and block.ordered)
            or _END.fullmatch(surface)
            or _BOUNDARY.match(surface)
        ):
            heading = None
        scope = table or heading
        if not scope:
            adverse_scope = False
        elif _CONTEXT.search(surface) or _WIDENING.search(surface):
            adverse_scope = True
        if adverse_scope:
            issues.add("SECTION_SCOPE_UNCONFIRMED")
        if not scope and not (_CONTEXT.search(surface) or _WIDENING.search(surface)):
            continue
        if not public_excerpt(block.text, block.locator) or (
            scope and not public_excerpt(scope.text, scope.locator)
        ):
            issues.add("SEGMENT_OMITTED")
            continue
        if len(segments) >= limit:
            issues.add("SEGMENT_LIMIT")
            break
        if row:
            issues.add("TABLE_SCOPE_UNRESOLVED")
        if block.kind == "footnote":
            issues.add("FOOTNOTE_SCOPE_UNRESOLVED")
        item = {
            "role": "qualification" if scope else "context",
            "scope_unresolved": bool(
                adverse_scope
                or block.review
                or _CONTEXT.search(surface)
                or _WIDENING.search(surface)
            ),
            "heading": _citation(scope) if scope else None,
            "citations": [_citation(block)],
            "layout": "table" if row else block.kind,
            "group": block.group,
            "parent": block.parent,
            "block": block.id,
            "ordinal": block.ordinal,
            "depth": block.depth,
            "text": block.text,
        }
        key = digest(json_text([doc.document_id, doc.content_sha256, item]))[:24]
        segments.append(item | {"segment_id": key})
    return segments, issues
