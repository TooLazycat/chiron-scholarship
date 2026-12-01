"""Independently check a proposed predicate against its entire issued public list item."""

import re
import unicodedata
from decimal import Decimal

from .core import json_text
from .eligibility import validate_rule
from .notice_semantics import condition_rule

# Remove only a leading list marker. An ordinal embedded inside a condition is meaningful.
_MARKER = re.compile(r"^\s*(?:[①-⑳]|\d{1,2}[.)]|[가나다라마바사아자차카타파하][.)]|[-*•●○▪])\s*")
_ENROLLMENT = {
    "재학": "enrolled",
    "휴학": "leave",
    "졸업": "graduated",
    "졸업예정": "expected_graduate",
    "수료": "completed",
}
_STATUS = re.compile(
    r"(?:학적(?:\s*상태)?\s*[:：]\s*(재학|휴학|졸업예정|졸업|수료)"
    r"|(재학|휴학|수료)\s*(?:중인|상태인)\s*(?:사람|학생|자))"
)


def ordered(rule):
    if "operator" not in rule:
        if rule["kind"] == "gpa":

            def number(v):
                return format(Decimal(str(v)).normalize(), "f")

            value = rule["value"]
            rule = rule | {
                "value": [number(x) for x in value] if isinstance(value, list) else number(value)
            }
            if "scale" in rule:
                rule["scale"] = number(rule["scale"])
        elif rule["kind"] == "year_in":
            rule = rule | {"value": sorted(set(rule["value"]))}
        return rule
    children = sorted((ordered(r) for r in rule["conditions"]), key=json_text)
    return {"operator": rule["operator"], "conditions": children}


def leaf_meaning(quote):
    text = unicodedata.normalize("NFKC", _MARKER.sub("", quote, count=1)).strip().rstrip(".")
    status = _STATUS.fullmatch(text)
    if status:
        return {"kind": "enrollment", "value": _ENROLLMENT[status[1] or status[2]]}
    return condition_rule(text)


def match_leaf(quote, proposed):
    """The proposed value must account for the whole item, including qualifiers and negation."""
    if not isinstance(quote, str) or not 0 < len(quote) <= 1000 or not isinstance(proposed, dict):
        return False
    try:
        validate_rule(proposed)
        expected = leaf_meaning(quote)
        validate_rule(expected)
    except (TypeError, ValueError, KeyError):
        return False
    pending = [expected]
    while pending:
        item = pending.pop()
        if item.get("kind") == "unparsed":
            return False
        pending.extend(item.get("conditions", ()))
    return ordered(expected) == ordered(proposed)
