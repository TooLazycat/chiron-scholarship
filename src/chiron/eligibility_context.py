"""Optional, purpose-limited facts for career and scholarship eligibility comparisons."""

import re
from calendar import monthrange
from datetime import date
from decimal import Decimal

SENSITIVE_FIELDS = frozenset({"citizenship", "disability_registered"})
PERIODS = {"previous_term", "cumulative"}
SCORES = {"percentile", "score_100"}
TERM_FIELDS = {
    "entry_type": {"freshman", "continuing", "transfer", "readmitted"},
    "work_study_status": {
        "applied",
        "selected",
        "participating",
        "not_applied",
        "not_selected",
        "not_participating",
    },
    "regular_semester_exceeded": bool,
    "completed_semesters": int,
    "registered_semesters": int,
}
ENUMS = {
    "institution_type": {"university", "junior_college", "graduate_school", "high_school"},
    "employment_status": {"employed", "unemployed", "self_employed"},
}
EXTENDED_KINDS = frozenset(
    {
        *SCORES,
        *TERM_FIELDS,
        *ENUMS,
        *SENSITIVE_FIELDS,
        "academic_term",
        "activity",
        "reference",
        "work_period",
        "language_score",
        "work_experience_months",
    }
)
_DECLARATIONS = {"activity": "activities", "reference": "references", "work_period": "work_periods"}
_CONTEXT_KEYS = (EXTENDED_KINDS - _DECLARATIONS.keys()) | {
    "residences",
    "qualifications",
    *_DECLARATIONS.values(),
}
_BASES = {"resident_registration", "current"}
_OPERATORS = {"eq", "gte", "gt", "lte", "lt", "between"}


def _text(value):
    if not isinstance(value, str) or not (0 < len(value.strip()) <= 100) or not value.isprintable():
        raise ValueError("Use a short nonempty eligibility label")
    return value.strip()


def _term(value):
    if not isinstance(value, str) or not re.fullmatch(r"20\d\d-[12]", value):
        raise ValueError("Use an academic term such as 2026-2")
    return value


def _day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", value):
        raise ValueError("Use an ISO calendar date")
    return date.fromisoformat(value)


def _number(value, high, *, count=False):
    if count:
        if type(value) is not int or not 0 <= value <= high:
            raise ValueError("Expected a non-negative integer within the supported range")
        return value
    if type(value) not in (int, float, str) or not re.fullmatch(
        r"\d{1,5}(?:\.\d{1,4})?", str(value)
    ):
        raise ValueError("Expected a non-negative decimal score")
    if Decimal(str(value)) > high:
        raise ValueError("Score exceeds the supported range")
    return str(Decimal(str(value)))


def _country(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{2}", value):
        raise ValueError("Use a two-letter uppercase country code")
    return value


def _scalar(kind, value):
    if kind in SCORES:
        return _number(value, 100)
    if kind in {"regular_semester_exceeded", "disability_registered"}:
        if type(value) is not bool:
            raise ValueError("A stated Boolean is required")
        return value
    if kind in {"completed_semesters", "registered_semesters", "work_experience_months"}:
        return _number(value, 1200 if kind == "work_experience_months" else 100, count=True)
    if kind in {"activity", "reference"}:
        return _text(value)
    if kind == "work_period":
        return _period_dates(value)
    if kind == "academic_term":
        return _term(value)
    if kind == "citizenship":
        return _country(value)
    if kind == "language_score":
        return _number(value, 10000)
    allowed = TERM_FIELDS.get(kind) or ENUMS[kind]
    if not isinstance(value, str) or value not in allowed:
        raise ValueError(f"Unknown {kind} value")
    return value


def validate_context_rule(node):
    kind = node["kind"]
    numeric = kind in SCORES | {
        "registered_semesters",
        "completed_semesters",
        "language_score",
        "work_experience_months",
    }
    required = {"kind", "value"} | ({"op"} if numeric else set())
    if kind in SCORES:
        required.add("period")
    label = {"language_score": "test", "work_experience_months": "domain"}.get(kind)
    if label:
        required.add(label)
    optional = {"term"} if kind in SCORES | TERM_FIELDS.keys() else set()
    if kind == "language_score":
        optional = {"scale"}
        if "scale" in node:
            scale = Decimal(_number(node["scale"], 10000))
            vals = (
                node["value"]
                if node.get("op") == "between" and isinstance(node.get("value"), list)
                else [node.get("value")]
            )
            if scale == 0 or any(Decimal(_number(v, 10000)) > scale for v in vals):
                raise ValueError("Language score exceeds its declared scale")
    if not required <= node.keys() or node.keys() - (required | optional):
        raise ValueError("Invalid fields for eligibility predicate")
    if "period" in node and (not isinstance(node["period"], str) or node["period"] not in PERIODS):
        raise ValueError("Academic score requires previous_term or cumulative")
    if "term" in node:
        _term(node["term"])
    if label:
        _text(node[label])
    if numeric and (not isinstance(node["op"], str) or node["op"] not in _OPERATORS):
        raise ValueError("Invalid numeric comparator")
    if node.get("op") == "between":
        values = node["value"]
        if (
            not isinstance(values, list)
            or len(values) != 2
            or Decimal(str(_scalar(kind, values[0]))) > Decimal(str(_scalar(kind, values[1])))
        ):
            raise ValueError("Invalid comparison range")
    else:
        _scalar(kind, node["value"])


def _record(kind, row):
    if not isinstance(row, dict) or "value" not in row or row.keys() - {"value", "term"}:
        raise ValueError("Academic observation needs a value and optional term")
    result = {"value": _scalar(kind, row["value"])}
    if "term" in row:
        result["term"] = _term(row["term"])
    return result


def _residences(value):
    if not isinstance(value, dict) or not value or value.keys() - _BASES:
        raise ValueError("Distinguish registered and current residences")
    output = {}
    for basis, row in value.items():
        if (
            not isinstance(row, dict)
            or "path" not in row
            or row.keys() - {"path", "since", "as_of"}
        ):
            raise ValueError("Residence needs a region hierarchy and optional dates")
        if not isinstance(row["path"], list) or not 1 <= len(row["path"]) <= 4:
            raise ValueError("Use administrative levels only, from broad to specific")
        result = {"path": [_text(level) for level in row["path"]]}
        for key in ("since", "as_of"):
            if key in row:
                result[key] = _day(row[key]).isoformat()
        if "since" in result and "as_of" in result and result["since"] > result["as_of"]:
            raise ValueError("Residence start must not be later than observation")
        output[basis] = result
    return output


def _period_dates(value):
    if not isinstance(value, dict) or value.keys() != {"start", "end"}:
        raise ValueError("Use a closed work period with start and end dates")
    start, end = _day(value["start"]), _day(value["end"])
    if start > end:
        raise ValueError("Invalid work period")
    return {"start": start.isoformat(), "end": end.isoformat()}


def _named_declarations(key, value):
    if not isinstance(value, dict) or not value or len(value) > 40:
        raise ValueError("Provide a bounded mapping of named eligibility facts")
    output = {}
    for raw_name, item in value.items():
        name = _text(raw_name).casefold()
        if name in output:
            raise ValueError("Duplicate named eligibility fact")
        if key in {"activities", "references"}:
            if type(item) is not bool:
                raise ValueError("Declare whether the named requirement is fulfilled")
            output[name] = item
        elif key == "qualifications":
            if (
                not isinstance(item, dict)
                or item.get("status") not in ("held", "pending", "expired", "revoked", "not_held")
                or item.keys() - {"status", "as_of", "grade", "acquired_on", "valid_until"}
            ):
                raise ValueError(
                    "Supply the reviewed credential status and optional dates or grade"
                )
            row = {"status": item["status"]}
            if "grade" in item:
                row["grade"] = _text(item["grade"])
            for field in ("as_of", "acquired_on", "valid_until"):
                if field in item:
                    row[field] = _day(item[field]).isoformat()
            if (
                row.get("acquired_on")
                and row.get("valid_until")
                and row["valid_until"] < row["acquired_on"]
            ):
                raise ValueError("Credential validity ends before its issue date")
            output[name] = row
        elif key == "language_score" and isinstance(item, dict):
            if item.keys() != {"value", "scale"} or Decimal(_number(item["scale"], 10000)) <= 0:
                raise ValueError("An exam mark requires its recorded value and scale")
            output[name] = {
                "value": _number(item["value"], Decimal(str(item["scale"]))),
                "scale": _number(item["scale"], 10000),
            }
        else:
            output[name] = _scalar(key, item)
    return output


def _work_periods(value):
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError("Provide at most 100 declared work intervals")
    rows = []
    for item in value:
        if (
            not isinstance(item, dict)
            or item.keys() != {"start", "end", "available"}
            or type(item["available"]) is not bool
        ):
            raise ValueError("Work availability needs dated start, end and a Boolean")
        row = _period_dates({k: item[k] for k in ("start", "end")}) | {
            "available": item["available"]
        }
        if any(
            r["available"] != row["available"]
            and r["start"] <= row["end"]
            and r["end"] >= row["start"]
            for r in rows
        ):
            raise ValueError("Contradictory availability declarations for overlapping dates")
        rows.append(row)
    return sorted(rows, key=lambda r: (r["start"], r["end"]))


def _availability(target, periods):
    from_day, through = _day(target["start"]).toordinal(), _day(target["end"]).toordinal()
    ranges = []
    for r in periods:
        start, end = _day(r["start"]).toordinal(), _day(r["end"]).toordinal()
        if end >= from_day and start <= through:
            if r["available"] is False:
                return False
            ranges.append((start, end))
    for start, end in sorted(ranges):
        if start > from_day:
            return None
        from_day = max(from_day, end + 1)
        if from_day > through:
            return True
    return None


def compare_credential(node, qualifications):
    name = node["value"].casefold()
    row = qualifications.get(name)
    if not row:
        return None
    ref = node.get("as_of")
    if (
        ref
        and row.get("as_of") != ref
        and not (
            row.get("status") == "held"
            and row.get("acquired_on")
            and row["acquired_on"] <= ref <= row.get("as_of", "")
        )
    ):
        return None
    if row.get("status") != "held":
        return False
    if ref and row.get("valid_until") and row["valid_until"] < ref:
        return False
    if "grade" in node and not row.get("grade"):
        return None
    return "grade" not in node or node["grade"].casefold() == row["grade"].casefold()


def private_eligibility_context(data, consent_fields=()):
    if not isinstance(data, dict) or data.keys() - _CONTEXT_KEYS:
        raise ValueError("Unsupported eligibility context field")
    if not isinstance(consent_fields, (tuple, list)) or not all(
        isinstance(s, str) for s in consent_fields
    ):
        raise ValueError("Explicitly list each consented sensitive field")
    if set(consent_fields) != SENSITIVE_FIELDS.intersection(data):
        raise ValueError("Matching per-field consent is required to store sensitive facts")
    result = {}
    for key, value in data.items():
        if key == "citizenship":
            if not isinstance(value, list) or not 1 <= len(value) <= 12:
                raise ValueError("Supply explicitly declared citizenship codes")
            result[key] = sorted({_country(code) for code in value})
        elif key in SCORES:
            if not isinstance(value, dict) or not value or value.keys() - PERIODS:
                raise ValueError("Name the academic period of each score")
            result[key] = {period: _record(key, row) for period, row in value.items()}
        elif key in TERM_FIELDS:
            result[key] = _record(key, value)
        elif key in {
            "language_score",
            "work_experience_months",
            "qualifications",
            "activities",
            "references",
        }:
            result[key] = _named_declarations(key, value)
        elif key == "work_periods":
            result[key] = _work_periods(value)
        elif key == "residences":
            result[key] = _residences(value)
        else:
            result[key] = _scalar(key, value)
    return result


def _matches_number(actual, node):
    actual = Decimal(str(actual))
    raw = node["value"]
    if node["op"] == "between":
        return Decimal(str(raw[0])) <= actual <= Decimal(str(raw[1]))
    expected = Decimal(str(raw))
    return {
        "gte": actual >= expected,
        "gt": actual > expected,
        "lte": actual <= expected,
        "lt": actual < expected,
        "eq": actual == expected,
    }[node["op"]]


def compare_context(node, facts):
    kind = node["kind"]
    actual = facts.get(_DECLARATIONS.get(kind, kind))
    if actual is None:
        return None
    if kind in {"activity", "reference"}:
        return actual.get(node["value"].casefold()) if isinstance(actual, dict) else None
    if kind == "work_period":
        return _availability(node["value"], actual)
    if kind == "citizenship":
        if (
            not isinstance(actual, list)
            or not actual
            or any(not isinstance(c, str) or not re.fullmatch(r"[A-Z]{2}", c) for c in actual)
        ):
            return None
        return node["value"] in actual
    if kind in SCORES:
        actual = actual.get(node["period"]) if isinstance(actual, dict) else None
    if kind in SCORES | TERM_FIELDS.keys():
        if not isinstance(actual, dict) or ("term" in node and actual.get("term") != node["term"]):
            return None
        actual = actual.get("value")
    if kind in {"language_score", "work_experience_months"}:
        label = node["test" if kind == "language_score" else "domain"].casefold()
        if not isinstance(actual, dict):
            return None
        actual = next(
            (v for k, v in actual.items() if isinstance(k, str) and k.casefold() == label), None
        )
    if actual is None:
        return None
    if kind == "language_score":
        # Named test versions and scoring scales must agree. Numeric values
        # alone cannot identify which scale a redesigned examination used.
        expected_scale = node.get("scale", 990 if label == "toeic" else None)
        if isinstance(actual, dict):
            if expected_scale is None or Decimal(str(expected_scale)) != Decimal(
                str(actual["scale"])
            ):
                return None
            actual = actual["value"]
        elif expected_scale is None or label != "toeic" or Decimal(str(expected_scale)) != 990:
            return None
        if Decimal(str(actual)) > Decimal(str(expected_scale)):
            return None
    try:
        actual = _scalar(kind, actual)
    except ValueError:
        return None
    if kind == "work_study_status" and actual != node["value"]:
        # Applying does not establish selection or ongoing participation.
        return (
            False
            if {actual, node["value"]}
            in (
                {"applied", "not_applied"},
                {"selected", "not_selected"},
                {"participating", "not_participating"},
            )
            else None
        )
    return _matches_number(actual, node) if "op" in node else actual == node["value"]


# Match only explicit administrative components. No town-to-province geocoding or
# neighbourhood inference. A province alone cannot disprove residence in its child.
_REGION_ALIASES = {
    "서울특별시": "서울",
    "인천광역시": "인천",
    "부산광역시": "부산",
    "대구광역시": "대구",
    "광주광역시": "광주",
    "대전광역시": "대전",
    "울산광역시": "울산",
    "세종특별자치시": "세종",
    "경기도": "경기",
    "강원특별자치도": "강원",
    "충청북도": "충북",
    "충청남도": "충남",
    "전북특별자치도": "전북",
    "전라남도": "전남",
    "경상북도": "경북",
    "경상남도": "경남",
    "제주특별자치도": "제주",
}


def _location_match(path, required):
    levels = [_REGION_ALIASES.get(level, level) for level in path]
    target = [_REGION_ALIASES.get(level, level) for level in required.split()]
    if not target or not levels:
        return None
    if target[0] != levels[0] and (
        target[0] not in _REGION_ALIASES.values() or levels[0] not in _REGION_ALIASES.values()
    ):
        # Locality names such as 중구 recur across provinces.
        return None
    if any(a != b for a, b in zip(levels, target, strict=False)):
        return False
    return True if len(target) <= len(levels) else None


def compare_residence(node, residences):
    basis = node.get("basis")
    if not basis:
        # A notice that does not identify which residence matters cannot choose
        # between two different declarations. Require consistent evidence.
        results = [compare_residence(node | {"basis": key}, residences) for key in residences]
        return results[0] if results and all(r == results[0] for r in results) else None
    row = residences.get(basis)
    if not row:
        return None
    target = node.get("as_of")
    if target and (
        not row.get("as_of") or (row.get("since") or row["as_of"]) > target or row["as_of"] < target
    ):
        return None
    outcome = _location_match(
        row["path"], node["value"] if node["kind"] == "region" else node.get("region", "")
    )
    if outcome is not True or node["kind"] == "region":
        return outcome
    if not target or not row.get("since"):
        return None
    start, end = _day(row["since"]), _day(target)
    # Compare anniversaries exactly. A non-existent anniversary (e.g. Jan 31
    # plus one month) needs the notice's explicit month-end policy.
    bounds = []
    for months in node["value"] if node["op"] == "between" else [node["value"]]:
        yy, mm = divmod(start.month - 1 + months, 12)
        y, m = start.year + yy, mm + 1
        if y > 9999 or start.day > monthrange(y, m)[1]:
            return None
        bounds.append(date(y, m, start.day).toordinal())
    return _matches_number(
        end.toordinal(), node | {"value": bounds if node["op"] == "between" else bounds[0]}
    )


QUESTIONS = {
    "citizenship": "이 공고의 국적 조건을 로컬에서 확인할까요? 답변과 저장은 선택 사항입니다.",
    "disability_registered": "이 공고의 장애 등록 조건을 로컬에서 확인할까요? 답변과 저장은 선택 사항입니다.",
    "percentile": "성적표에 표시된 해당 기간의 백분위는 얼마인가요?",
    "score_100": "성적표에 표시된 해당 기간의 100점 환산점수는 얼마인가요?",
    "entry_type": "해당 학기 입학 구분은 무엇인가요?",
    "work_study_status": "해당 학기 근로장학 신청 또는 참여 상태는 무엇인가요?",
    "completed_semesters": "해당 시점까지 몇 학기를 이수했나요?",
    "registered_semesters": "해당 시점까지 몇 학기를 등록했나요?",
    "activity": "공고에서 명시한 활동을 수행했나요?",
    "reference": "공고에서 명시한 추천을 받았나요?",
    "work_period": "명시된 시작일부터 종료일까지 근무가 가능한가요?",
    "regular_semester_exceeded": "해당 학기에 정규학기 수를 초과했나요?",
    "academic_term": "해당 학기는 몇 년도 몇 학기인가요?",
    "institution_type": "재학 또는 졸업한 교육기관의 공식 유형은 무엇인가요?",
    "employment_status": "이 공고의 고용 상태 요건에 해당하나요?",
    "language_score": "요구한 어학 시험의 확인된 성적이 있나요?",
    "work_experience_months": "요구한 업무 분야에서 확인된 경력 기간은 몇 개월인가요?",
}
