"""Independently check a proposed predicate against its entire issued public list item."""

import re
import unicodedata
from decimal import Decimal
from itertools import product

from .condition_text import corroborated_interval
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
        if rule["kind"] in {"gpa", "percentile", "score_100", "language_score"}:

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
    children = [ordered(r) for r in rule["conditions"]]
    if rule["operator"] == "all" and len(children) == 2:
        # Two closed comparisons read the same datum (including unknown) only
        # when every contextual qualifier is identical, e.g. term and GPA scale.
        bounds = {child.get("op"): child for child in children}
        if bounds.keys() == {"gte", "lte"}:
            lower, upper = bounds["gte"], bounds["lte"]
            attrs = {k: v for k, v in lower.items() if k not in ("op", "value")}
            if (
                attrs.get("kind")
                in {
                    "aid_bracket",
                    "credits",
                    "gpa",
                    "percentile",
                    "score_100",
                    "language_score",
                    "completed_semesters",
                    "registered_semesters",
                }
                and attrs == {k: v for k, v in upper.items() if k not in ("op", "value")}
                and Decimal(str(lower["value"])) <= Decimal(str(upper["value"]))
            ):
                return attrs | {"op": "between", "value": [lower["value"], upper["value"]]}
    if rule["operator"] == "any":
        # All year_in predicates read the same profile field. A missing year is
        # unknown for every branch, so union also preserves the unknown case.
        years = {y for r in children if r.get("kind") == "year_in" for y in r["value"]}
        if years:
            children = [r for r in children if r.get("kind") != "year_in"]
            years_rule = {"kind": "year_in", "value": sorted(years)}
            if not children:
                return years_rule
            children.append(years_rule)
    return {"operator": rule["operator"], "conditions": sorted(children, key=json_text)}


def list_item_text(quote):
    return unicodedata.normalize("NFKC", _MARKER.sub("", quote, count=1)).strip().rstrip(".")


def leaf_meaning(quote):
    text = list_item_text(quote)
    status = _STATUS.fullmatch(text)
    if status:
        return {"kind": "enrollment", "value": _ENROLLMENT[status[1] or status[2]]}
    return corroborated_interval(text) or condition_rule(text)


def match_leaf(quote, proposed):
    """The proposed value must account for the whole item, including qualifiers and negation."""
    if not isinstance(quote, str) or not 0 < len(quote) <= 1000 or not isinstance(proposed, dict):
        return False
    return equivalent_meaning(leaf_meaning(quote), proposed) is True


def _constraint_atom(rule):
    """Ages, brackets and credit counts are integral; residence uses anniversary dates."""
    if rule["kind"] not in {"age", "aid_bracket", "credits"}:
        return json_text(rule)
    op, value = rule["op"], rule["value"]
    if op == "gt":
        rule = rule | {"op": "gte", "value": value + 1}
    elif op == "lt":
        rule = rule | {"op": "lte", "value": value - 1}
    elif op == "between" and value[0] == value[1]:
        rule = rule | {"op": "eq", "value": value[0]}
    return json_text(rule)


def _compile(rule, atoms):
    if "operator" in rule:
        return rule["operator"], tuple(_compile(c, atoms) for c in rule["conditions"])
    key = _constraint_atom(rule)
    atoms.add(key)
    return key


def _truth(tree, values):
    if isinstance(tree, str):
        return values[tree]
    op, children = tree
    if op == "not":
        return 2 - _truth(children[0], values)
    aggregate = min if op == "all" else max
    return aggregate(_truth(child, values) for child in children)


def equivalent_meaning(expected, proposed):
    """Prove equivalence with precisely the same cited predicates, including missing facts."""
    try:
        validate_rule(proposed)
        validate_rule(expected)
    except (KeyError, TypeError, ValueError):
        return None
    pending = [expected, proposed]
    while pending:
        rule = pending.pop()
        if rule.get("kind") == "unparsed":
            return None
        pending.extend(rule.get("conditions", ()))
    expected, proposed = ordered(expected), ordered(proposed)
    if expected == proposed:
        return True
    known, offered = set(), set()
    left, right = _compile(expected, known), _compile(proposed, offered)
    if known == offered and len(known) <= 6:
        # False, unknown and true. Binary truth tables alone would permit A OR NOT A
        # to turn absent applicant evidence into a positive decision.
        names = sorted(known)
        for states in product(range(3), repeat=len(names)):
            values = dict(zip(names, states, strict=True))
            if _truth(left, values) != _truth(right, values):
                return False
        return True
    elif known == offered:
        return None  # The enumeration budget cannot establish semantic disagreement.
    return False
