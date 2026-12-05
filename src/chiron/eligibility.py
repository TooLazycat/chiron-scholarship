"""Evidence-bound rule evaluation shared by all opportunity modes."""

import re
import unicodedata
from datetime import date
from decimal import Decimal, InvalidOperation

from .eligibility_context import (
    EXTENDED_KINDS,
    compare_context,
    compare_credential,
    compare_residence,
    validate_context_rule,
)
from .qualifications import qualification_condition
from .region_scope import compare_region

PERIODS = {"previous_term", "cumulative"}
COUNTS = {"credits": 500, "aid_bracket": 10, "age": 120, "residency_months": 1440}
TEXT_KINDS = {
    "enrollment",
    "education_level",
    "training",
    "nomination",
    "major",
    "institution",
    "institution_name",
    "campus",
    "region",
    "credential",
    "skill",
    "prior_award",
    "prior_award_type",
    "graduation_by",
    "unparsed",
}
BOOL_KINDS = {"multichild", "work_available"}
FINANCIAL_FIELDS = frozenset(
    {
        "gpa",
        "credits",
        "aid_bracket",
        "residence",
        "age_at_date",
        "prior_awards",
        "multichild",
        "work_available",
        "support_goal",
    }
)


def _key(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def decimal(value, max_value):
    if type(value) not in (str, int, float) or not re.fullmatch(
        r"\d{1,4}(?:\.\d{1,4})?",
        str(value),
    ):
        raise ValueError("Expected a finite, nonnegative decimal")
    try:
        number = Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError("Invalid decimal") from error
    if not 0 <= number <= max_value:
        raise ValueError("Decimal exceeds its supported range")
    return number


def _integer(value, max_value):
    if type(value) is not int or not 0 <= value <= max_value:
        raise ValueError("Integer exceeds its supported range")
    return value


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Use an ISO calendar date")
    return date.fromisoformat(value)


def _term(value):
    if not isinstance(value, str) or not re.fullmatch(r"20\d{2}-[12]", value):
        raise ValueError("Use an academic term such as 2027-1")
    return value


def _dict(value, keys):
    if not isinstance(value, dict) or value.keys() != set(keys):
        raise ValueError("Unexpected profile or rule fields")
    return value


def _name(value):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 120 or not value.isprintable():
        raise ValueError("Invalid short label")
    return value.strip()


def private_financial_profile(data):
    """Accept only facts used in eligibility or scheduling; dates are explicit."""
    if not isinstance(data, dict) or data.keys() - FINANCIAL_FIELDS:
        raise ValueError("Unexpected financial profile fields")
    result = {}
    for key, value in data.items():
        if key in {"gpa", "credits"}:
            if not isinstance(value, dict) or not value or value.keys() - PERIODS:
                raise ValueError("Use previous_term or cumulative for academic values")
            rows = {}
            for period, item in value.items():
                if key == "gpa":
                    if not isinstance(item, dict) or set(item) not in (
                        {"value", "scale"},
                        {"value", "scale", "term"},
                    ):
                        raise ValueError("Supply an explicit GPA and scale")
                    scale = decimal(item["scale"], 10)
                    if scale == 0:
                        raise ValueError("GPA scale must be positive")
                    rows[period] = {
                        "value": str(decimal(item["value"], scale)),
                        "scale": str(scale),
                    }
                    if "term" in item:
                        rows[period]["term"] = _term(item["term"])
                else:
                    if isinstance(item, dict):
                        _dict(item, ("value", "term"))
                        rows[period] = {
                            "value": _integer(item["value"], COUNTS["credits"]),
                            "term": _term(item["term"]),
                        }
                    else:
                        rows[period] = _integer(item, COUNTS["credits"])
            result[key] = rows
        elif key == "aid_bracket":
            _dict(value, ("value", "term"))
            result[key] = {"value": _integer(value["value"], 10), "term": _term(value["term"])}
        elif key == "residence":
            if (
                not isinstance(value, dict)
                or "region" not in value
                or value.keys() - {"region", "since", "basis"}
            ):
                raise ValueError("Use a region and an optional residence start date")
            result[key] = {"region": _name(value["region"])}
            if "basis" in value:
                if value["basis"] not in ("resident_registration", "current"):
                    raise ValueError("Unknown residence basis")
                result[key]["basis"] = value["basis"]
            if "since" in value:
                result[key]["since"] = _date(value["since"]).isoformat()
        elif key == "age_at_date":
            _dict(value, ("value", "as_of"))
            result[key] = {
                "value": _integer(value["value"], 120),
                "as_of": _date(value["as_of"]).isoformat(),
            }
        elif key == "prior_awards":
            if not isinstance(value, list) or len(value) > 30:
                raise ValueError("Expected at most 30 prior awards")
            result[key] = []
            for row in value:
                if not isinstance(row, dict) or set(row) not in (
                    {"name", "term"},
                    {"name", "term", "purpose"},
                ):
                    raise ValueError("Use a named award, term and optional award purpose")
                award = {"name": _name(row["name"]), "term": _term(row["term"])}
                if "purpose" in row:
                    if row["purpose"] not in ("living", "tuition"):
                        raise ValueError("Unknown award purpose")
                    award["purpose"] = row["purpose"]
                result[key].append(award)
        elif key in BOOL_KINDS:
            if type(value) is not bool:
                raise ValueError("Expected a Boolean declaration")
            result[key] = value
        elif key == "support_goal":
            if value not in ("tuition", "living", "work", "any"):
                raise ValueError("Unknown support goal")
            result[key] = value
    return result


def validate_rule(rule):
    """Validate the bounded JSON tree without interpreting a notice as executable code."""
    remaining = 50

    def visit(node, depth):
        nonlocal remaining
        remaining -= 1
        if remaining < 0 or depth > 7 or not isinstance(node, dict):
            raise ValueError("Invalid qualification expression")
        if "operator" in node:
            _dict(node, ("operator", "conditions"))
            operator, children = node["operator"], node["conditions"]
            if (
                operator not in ("all", "any", "not")
                or not isinstance(children, list)
                or not children
            ):
                raise ValueError("Invalid logical operator")
            if operator == "not" and len(children) != 1:
                raise ValueError("NOT requires one condition")
            for child in children:
                visit(child, depth + 1)
            return
        kind, operand = node.get("kind"), node.get("value")
        if isinstance(kind, str) and kind in EXTENDED_KINDS:
            validate_context_rule(node)
            return
        contextual = {
            "gpa": {"period", "scale", "term"},
            "credits": {"period", "term"},
            "aid_bracket": {"term"},
            "residency_months": {"as_of", "region", "basis"},
            "region": {"basis", "as_of"},
            "credential": {"grade", "as_of"},
            "age": {"as_of"},
            "prior_award": {"term"},
            "prior_award_type": {"term"},
        }
        if not isinstance(kind, str) or node.keys() - (
            {"kind", "value", "op"} | contextual.get(kind, set())
        ):
            raise ValueError("Unsupported qualification field")
        if "basis" in node and node["basis"] not in ("resident_registration", "current"):
            raise ValueError("Unknown required residence basis")
        if kind in COUNTS or kind == "gpa":
            op = node.get("op")
            if op not in ("eq", "gt", "lt", "gte", "lte", "between"):
                raise ValueError("Unknown numeric comparison")
            scale = decimal(node["scale"], 10) if kind == "gpa" and "scale" in node else None
            if scale == 0:
                raise ValueError("GPA scale must be positive")
            values = operand if op == "between" else [operand]
            if not isinstance(values, list) or len(values) != (2 if op == "between" else 1):
                raise ValueError("Invalid numeric operands")
            values = [
                decimal(value, scale or 10) if kind == "gpa" else _integer(value, COUNTS[kind])
                for value in values
            ]
            if values != sorted(values):
                raise ValueError("Invalid comparison range")
            if kind in ("gpa", "credits") and node.get("period") not in (
                "previous_term",
                "cumulative",
            ):
                raise ValueError("Academic criteria require a named period")
            if "term" in node:
                _term(node["term"])
            if "region" in node:
                _name(node["region"])
            if "as_of" in node:
                _date(node["as_of"])
        elif kind == "year_in":
            if (
                not isinstance(operand, list)
                or not operand
                or not all(type(year) is int and 1 <= year <= 8 for year in operand)
            ):
                raise ValueError("Invalid academic years")
        elif kind in BOOL_KINDS:
            if type(operand) is not bool:
                raise ValueError("Boolean requirement must be explicit")
        elif kind in TEXT_KINDS:
            if kind == "unparsed":
                if not isinstance(operand, str) or len(operand) > 240:
                    raise ValueError("Invalid unresolved requirement")
            else:
                _name(operand)
            if kind == "prior_award_type" and operand not in ("living", "tuition"):
                raise ValueError("Unknown award purpose")
            if "grade" in node:
                _name(node["grade"])
            if kind == "graduation_by":
                _date(operand)
            if "as_of" in node:
                _date(node["as_of"])
            if "term" in node:
                _term(node["term"])
        else:
            raise ValueError("Unknown qualification kind")
        if kind not in COUNTS and kind != "gpa" and "op" in node:
            raise ValueError("Use structured boolean operators for nonnumeric predicates")

    visit(rule, 0)
    return rule


_CONTEXT = {
    "age": {"as_of": "REFERENCE_DATE_UNSPECIFIED"},
    "residency_months": {"as_of": "REFERENCE_DATE_UNSPECIFIED", "region": "REGION_UNSPECIFIED"},
    "gpa": {"scale": "GPA_SCALE_UNSPECIFIED", "period": "TERM_UNSPECIFIED"},
    "aid_bracket": {"term": "TERM_UNSPECIFIED"},
    "prior_award": {"term": "TERM_UNSPECIFIED"},
    "prior_award_type": {"term": "TERM_UNSPECIFIED"},
}


CONTEXT_GAPS = frozenset(reason for context in _CONTEXT.values() for reason in context.values())


def rule_gaps(rule):
    """Validate the bounded expression *before* visiting every branch, including unused ORs."""
    try:
        validate_rule(rule)
    except (ValueError, TypeError, KeyError):
        return {"RULE_UNPARSED"}

    gaps = set()
    pending = [rule]
    while pending:
        node = pending.pop()
        if "operator" in node:
            pending.extend(node["conditions"])
        elif node["kind"] == "unparsed":
            gaps.add("RULE_UNPARSED")
            if re.search(r"다만|예외|제외하되|단\s*[,，:]", node["value"]):
                gaps.add("EXCEPTION_UNRESOLVED")
        else:
            for key, reason in _CONTEXT.get(node["kind"], {}).items():
                if key not in node:
                    gaps.add(reason)
    return gaps


def _comparison(value, operand, op):
    if value is None:
        return None
    if op == "between":
        return operand[0] <= value <= operand[1]
    if op == "gt":
        return value > operand
    if op == "lt":
        return value < operand
    if op == "gte":
        return value >= operand
    if op == "lte":
        return value <= operand
    return value == operand


def _numeric_condition(node, financial) -> bool | None:
    kind, expected, op = node["kind"], node["value"], node["op"]
    actual = None
    if kind == "gpa":
        if (reported := financial.get("gpa", {}).get(node["period"])) and "scale" in node:
            scale = decimal(node["scale"], 10)
            if node.get("term") and reported.get("term") != node["term"]:
                return None
            if decimal(reported["scale"], 10) == scale:
                actual = decimal(reported["value"], scale)
            expected = (
                [decimal(v, scale) for v in expected]
                if op == "between"
                else decimal(expected, scale)
            )
    elif kind == "credits":
        record = financial.get("credits", {}).get(node["period"])
        if isinstance(record, dict):
            if not node.get("term") or record.get("term") == node["term"]:
                actual = record.get("value")
        elif not node.get("term"):
            actual = record
    elif kind == "aid_bracket":
        reported = financial.get("aid_bracket", {})
        if node.get("term") and reported.get("term") == node["term"]:
            actual = reported["value"]
    elif kind == "age":
        reported = financial.get("age_at_date", {})
        if node.get("as_of") and reported.get("as_of") == node["as_of"]:
            actual = reported["value"]
    else:
        reported = financial.get("residence", {})
        target, since = node.get("as_of"), reported.get("since")
        if node.get("basis") and reported.get("basis") != node["basis"]:
            return None
        if target and since and node.get("region"):
            location = compare_region(reported["region"], node["region"], as_of=target, since=since)
            if location is not True:
                return location
            start, end = _date(since), _date(target)
            if end < start:
                return False
            # Compare the as-of day to the exact anniversary. Truncating to whole
            # months would treat the day after a one-year anniversary as exactly one year.
            boundaries = []
            for months in expected if op == "between" else [expected]:
                years, month = divmod(start.month - 1 + months, 12)
                try:
                    boundaries.append(start.replace(year=start.year + years, month=month + 1))
                except ValueError:
                    # A month-end/leap-day rollover needs an explicit policy from the notice.
                    return None
            return _comparison(end, boundaries if op == "between" else boundaries[0], op)
    return _comparison(actual, expected, op)


def _legacy_condition(node, profile) -> str:
    kind, expected = node["kind"], node["value"]
    financial = profile.get("financial_context", {})
    extra = profile.get("eligibility_context", {})
    if kind in EXTENDED_KINDS:
        matched = compare_context(node, extra)
    elif kind in {"region", "residency_months"} and "residences" in extra:
        matched = compare_residence(node, extra["residences"])
    elif kind == "region":
        # v0.3.3 records identify a place and optional basis, but no observation date.
        residence = financial.get("residence", {})
        matched = None
        if (
            residence.get("region")
            and not node.get("as_of")
            and (not node.get("basis") or node["basis"] == residence.get("basis"))
        ):
            matched = compare_region(residence["region"], expected)
    elif kind in COUNTS or kind == "gpa":
        matched = _numeric_condition(node, financial)
    elif kind in BOOL_KINDS:
        matched = None if kind not in financial else financial[kind] is expected
    elif kind == "prior_award_type":
        history = financial.get("prior_awards")
        matched = None
        if history is not None and node.get("term"):
            awards = [record for record in history if record["term"] == node["term"]]
            if any(record.get("purpose") == expected for record in awards):
                matched = True
            elif all("purpose" in record for record in awards):
                matched = False
    elif kind == "prior_award":
        history = financial.get("prior_awards")
        matched = (
            None
            if history is None or "term" not in node
            else any(
                _key(record["name"]) == _key(expected) and record["term"] == node["term"]
                for record in history
            )
        )
    elif kind == "credential" and (
        "grade" in node or "as_of" in node or expected.casefold() in extra.get("qualifications", {})
    ):
        matched = compare_credential(node, extra.get("qualifications", {}))
    elif kind in {"credential", "skill"}:
        keys = ("skills", "certifications") if kind == "skill" else ("certifications",)
        declared = [profile[key] for key in keys if key in profile]
        matched = (
            any(_key(expected) == _key(item) for values in declared for item in values)
            if declared
            else None
        )
    elif kind == "major":
        value = profile.get("major")
        if value is None:
            matched = None
        else:
            required = _key(expected).removesuffix("전공")
            declared = _key(value).removesuffix("전공")
            # 환경공학과 and 환경공학 differ by 과. Removing 학과 from both
            # would also certify an unrelated or truncated label such as 환경공.
            long, short = sorted((required, declared), key=len, reverse=True)
            if long == short or (long.endswith("학과") and long[:-1] == short):
                matched = True
            elif long.endswith("학과") and long[:-2] == short:
                matched = None
            else:
                matched = False
    elif kind == "unparsed":
        matched = None
    else:
        lookup = {
            "graduation_by": "graduation_date",
            "institution": "institution_id",
            "institution_name": "institution",
            "year_in": "year",
        }
        value = profile.get(lookup.get(kind, kind))
        matched = (
            None
            if value is None
            else (
                _date(value) <= _date(expected)
                if kind == "graduation_by"
                else value in expected
                if kind == "year_in"
                else _key(value) == _key(expected)
            )
        )
    return "unknown" if matched is None else "met" if matched else "unmet"


def _record_verdict(node, profile):
    if node["kind"] == "nomination" or (
        node["kind"] == "reference" and "_scoped_requirement_results" in profile
    ):
        status = profile.get("_scoped_requirement_results", {}).get(
            (node["kind"], node["value"]), "unknown"
        )
        return status, False
    prior = "unknown" if node["kind"] == "training" else _legacy_condition(node, profile)
    observed = (
        qualification_condition(node, profile) if profile.get("qualification_records") else None
    )
    conflict = observed == "conflicting" or {prior, observed} == {"met", "unmet"}
    if conflict:
        return "unknown", True
    return observed if observed is not None else prior, False


def check_condition(node, profile) -> str:
    return _record_verdict(node, profile)[0]


def condition_conflicts(node, profile) -> bool:
    return _record_verdict(node, profile)[1]


def evaluate_rule(rule, profile) -> tuple[str, list[dict]]:
    try:
        validate_rule(rule)
    except ValueError:
        return "unknown", []

    def visit(node, path, negated=None):
        operator = node.get("operator")
        if not operator:
            status = check_condition(node, profile)
            check = {**node, "status": status, "path": path}
            if negated is not None:
                check["under_negation"] = negated
            return status, [check], [check] if status == "unknown" else []
        results = [
            visit(
                child, f"{path}.conditions[{index}]", not negated if operator == "not" else negated
            )
            for index, child in enumerate(node["conditions"])
        ]
        if operator == "not":
            state, checks, pending = results[0]
            return {"met": "unmet", "unmet": "met"}.get(state, "unknown"), checks, pending
        states = {state for state, _, _ in results}
        decisive, other = ("unmet", "met") if operator == "all" else ("met", "unmet")
        state = decisive if decisive in states else "unknown" if "unknown" in states else other
        checks = [check for _, rows, _ in results for check in rows]
        pending = [check for _, _, rows in results for check in rows] if state == "unknown" else []
        return state, checks, pending

    state, checks, pending = visit(rule, "required")
    for check in pending:
        check["may_resolve_decision"] = True
    return state, checks
