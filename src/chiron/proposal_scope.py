"""Corroborate a host's expression using a bounded publisher list and three-valued logic."""

import json
import re
from dataclasses import replace

from .collectors.eligibility_excerpts import CONTACT
from .compositional_requirements import _operator
from .core import EvidenceStatus, digest, json_text
from .reviewed_nodes import equivalent_meaning, leaf_meaning

WITNESS = "eligibility_list_witness"
METHOD = "reviewed-list-spans"
REVISION_WITNESS = "eligibility_revision_witness"
REVISION_METHOD = "reviewed-replacement-spans"
WITNESS_FOR_METHOD = {METHOD: WITNESS, REVISION_METHOD: REVISION_WITNESS}
_STUDENT = r"(재학생|휴학생|졸업생)"
_FORMER = re.compile(r"(?:지원|신청)\s*(?:자격|요건)\s*\(구\s*공고\)\s*[:：]\s*" + _STUDENT)
_FINAL = re.compile(
    r"최종\s*정정\s*사항\s*[:：]\s*종전\s*학적\s*요건을\s*폐지하고\s*"
    + _STUDENT
    + r"만\s*허용합니다\.\s*정정\s*기준은\s*이\s*공고\s*전체에\s*적용되며\s*"
    r"(?:추가|별도)\s*(?:요건|조건)은\s*없습니다\.?"
)


def capture_revision_witness(record, view):
    """Bind the obsolete statement and its complete notice-wide replacement to the source."""
    base = record.evidence.get("eligibility")
    if (
        len(view.blocks) != 2
        or view.issues
        or view.attachments
        or not base
        or base.status != EvidenceStatus.VERIFIED
        or base.content_sha256 != view.content_sha256
    ):
        return record
    former, amendment = view.blocks
    if (
        any(b.kind != "paragraph" or b.review or b.table for b in view.blocks)
        or not _FORMER.fullmatch(former.text)
        or not _FINAL.fullmatch(amendment.text)
        or base.quote != f"{former.text} {amendment.text}"
    ):
        return record
    spans = json_text([[len(b.text), b.locator] for b in view.blocks])
    return replace(
        record,
        evidence=record.evidence
        | {REVISION_WITNESS: replace(base, value=spans, method="detail-replacement-spans")},
    )


_HEADING = re.compile(r"(?:공통\s*)?(?:지원|신청|참가|선발)\s*(?:자격|요건|대상|조건)\s*[:：]?")
# The publisher must close both requirements and exclusions. A heading change alone is insufficient.
_CLOSE = re.compile(
    r"(?:이\s*밖에\s*)?(?:추가|별도|다른)\s*(?:지원\s*)?(?:요건|자격|조건)(?:\s*제한)?"
    r"\s*(?:이나|과|및)\s*제외\s*(?:사항|요건|조건|기준)(?:은|는|이|가)?\s*없(?:습니다|다|음)\.?"
)


def capture_list_witness(record, view):
    """Record the visible block boundaries, without interpreting items or deciding eligibility."""
    field = record.evidence.get("eligibility")
    blocks = view.blocks
    if (
        not field
        or field.status != EvidenceStatus.VERIFIED
        or field.content_sha256 != view.content_sha256
        or "requirements_coverage" in record.evidence
        or view.issues
        or view.attachments
        or not 5 <= len(blocks) <= 15
        or any(b.review or b.table or CONTACT.search(b.text) for b in blocks)
    ):
        return record
    heading, instruction, *items, closing = blocks
    if (
        heading.kind != "heading"
        or not _HEADING.fullmatch(heading.text)
        or instruction.kind != "paragraph"
        or closing.kind != "paragraph"
        or not _CLOSE.fullmatch(closing.text)
        or not items[0].group
        or any(b.kind != "item" or b.parent or b.group != items[0].group for b in items)
        or [b.ordinal for b in items] != list(range(1, len(items) + 1))
    ):
        return record
    operator, count = _operator(instruction.text)
    if not operator or (count is not None and count != len(items)):
        return record
    # Every character of the previously issued quote must belong to these blocks.
    if field.quote != " ".join(b.text for b in blocks):
        return record
    spans = json_text([[len(b.text), b.locator] for b in blocks])
    if len(spans) > 1000:
        return record
    witness = replace(field, value=spans, method="detail-closed-list-spans")
    return replace(record, evidence=record.evidence | {WITNESS: witness})


def _parts(fields, official_url, *, revision=False):
    witness = REVISION_WITNESS if revision else WITNESS
    row, title, base = (fields.get(k, {}) for k in (witness, "title", "eligibility"))
    if (
        not official_url
        or row.get("method")
        != ("detail-replacement-spans" if revision else "detail-closed-list-spans")
        or base.get("method") != "detail-labelled-text"
        or title.get("method") != "listing-detail-title-match"
        or not re.fullmatch(r"[a-f0-9]{64}", row.get("content_sha256") or "")
        or any(
            r.get("status") != EvidenceStatus.VERIFIED
            or r.get("url") != official_url
            or r.get("content_sha256") != row["content_sha256"]
            for r in (row, title, base)
        )
        or row.get("quote") != base.get("quote")
        or row.get("locator") != base.get("locator")
    ):
        return None
    text = row.get("quote")
    if not isinstance(text, str) or not 0 < len(text) <= 1000:
        return None
    try:
        spans = json.loads(row["value"])
        if not isinstance(spans, list) or len(spans) not in ((2,) if revision else range(5, 16)):
            return None
        parts, locators, start = [], [], 0
        for length, locator in spans:
            if (
                type(length) is not int
                or not 0 < length <= 1000
                or not isinstance(locator, str)
                or not 0 < len(locator) <= 160
                or locator in locators
                or (start and text[start - 1 : start] != " ")
            ):
                return None
            parts.append(text[start : start + length])
            locators.append(locator)
            start += length + 1
        if start != len(text) + 1:
            return None
    except (ValueError, TypeError, KeyError):
        return None
    if revision:
        former, final = parts
        replacement = _FINAL.fullmatch(final)
        if not _FORMER.fullmatch(former) or not replacement:
            return None
        return replacement[1], locators
    heading, instruction, *items, closing = parts
    op, count = _operator(instruction)
    if (
        not _HEADING.fullmatch(heading)
        or not _CLOSE.fullmatch(closing)
        or not op
        or count not in (None, len(items))
    ):
        return None
    return op, items, locators


def verify_list_scope(fields, official_url, proposed):
    """Return a verdict plus cited coordinates, or None if the source cannot establish meaning."""
    source = _parts(fields, official_url)
    if not source or not isinstance(proposed, dict):
        return None
    op, items, locators = source
    expected = {
        "operator": "any" if op == "none" else op,
        "conditions": [leaf_meaning(i) for i in items],
    }
    if op == "none":
        expected = {"operator": "not", "conditions": [expected]}
    matched = equivalent_meaning(expected, proposed)
    if matched is None:
        return None
    return {
        "status": "CORROBORATED" if matched else "CONFLICTING_EVIDENCE",
        "witness_sha256": digest(fields[WITNESS]["value"]),
        "operator_locator": locators[1],
        "item_locators": locators[2:-1],
        "closure_locator": locators[-1],
    }


def verify_revision_scope(fields, official_url, proposed):
    source = _parts(fields, official_url, revision=True)
    if not source:
        return None
    replacement, locators = source
    matched = equivalent_meaning(leaf_meaning(replacement), proposed)
    if matched is None:
        return None
    return {
        "status": "CORROBORATED" if matched else "CONFLICTING_EVIDENCE",
        "witness_sha256": digest(fields[REVISION_WITNESS]["value"]),
        "superseded_locator": locators[0],
        "replacement_and_closure_locator": locators[1],
    }
