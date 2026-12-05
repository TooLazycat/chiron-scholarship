"""Conservative structure for application tracks and Korean eligibility clauses."""

import json
import re
import unicodedata
from datetime import date, datetime

from .condition_text import explicit_condition
from .core import KST, EvidenceStatus, digest, iso
from .eligibility import validate_rule
from .region_scope import source_region_label

_SECTION_MARKS = " \t※■◆◇□○●◎▷▶★♣☞-*•ㆍ"
_COMMON = re.compile(r"^(?:\[(?:공통|전체|통합)\]|(?:공통|전체|통합)(?=$|\s|[:：]))\s*[:：]?\s*")
_TRACK = re.compile(
    r"^(?P<name>"
    r"(?:프로그램|과정)\s*(?:[①-⑳]|\d{1,2}(?:번)?|[A-Z](?![A-Za-z]))"
    r"|(?:제\s*)?\d{1,2}\s*(?:차|단계)(?:\s*(?:모집|전형))?"
    r"|(?:전형|트랙|부문|프로그램)\s+[A-Z](?![A-Za-z])"
    r"|[A-Z]\s*(?:트랙|전형|부문)"
    r"|[가-힣][가-힣A-Za-z0-9 ]{0,23}?\s*(?:전형|트랙|부문)(?=\s|[:：]|$)"
    r"|[가나다라]\s*군(?=\s|[:：]|$)"
    r")\s*"
)
_INLINE_FIELD = re.compile(
    r"(?:\s*[※|]\s*|\s+|^)(?=(?:(?:원서\s*)?(?:접수|신청|모집|지원|응모)\s*"
    r"(?:기간|일정|시작|마감|대상|자격|요건)|대\s*상|필수\s*(?:조건|자격)|우대\s*(?:조건|사항))"
    r"(?:일시|일)?(?:\s*[:：]|\s+\d))"
)
_CONNECTOR = re.compile(
    r"\s*(?:(?:그리고|및|AND)(?=\s|[(])|(?:또는|혹은|OR)(?=\s|[(]))\s*",
    re.I,
)
_ENROLLMENT = {
    "재학생": "enrolled",
    "휴학생": "leave",
    "졸업생": "graduated",
    "졸업예정자": "expected_graduate",
    "수료생": "completed",
}
_LEVEL = {"학부": "undergraduate", "대학원": "graduate"}
_CERT = re.compile(
    r"(?:자격증\s*[:：]?\s*)?"
    r"([A-Za-z][\w+.-]{1,29}|[가-힣]{2,20}(?:기사|기능사|산업기사))\s*"
    r"(?:자격증\s*)?(?:보유(?:자)?|소지(?:자)?|필수)$"
)
_ACADEMIC_PERIODS = {"직전학기": "previous_term", "누적": "cumulative"}
_ACADEMIC_CONTEXT = r"(?P<period>직전\s*학기|누적)"
_COMPARISONS = {"이상": "gte", "이하": "lte", "미만": "lt", "초과": "gt"}
_OPERATOR = r"(이상|이하|미만|초과)"
_TERM = r"(?:(20\d{2})\s*(?:학년도?|년)\s*([12])\s*학기\s*)?"
_STUDENT_GROUP = re.compile(
    r"^(?:(?P<prefix>.+?)\s+)?(?P<student>재학생|휴학생|졸업생|졸업예정자|수료생)\s+중\s+(?P<tail>.+)$"
)


def _academic_condition(text):
    # The named period and grading scale belong to this atom only.
    scale = r"\(\s*(\d(?:\.\d{1,2})?)\s*(?:점\s*)?만점(?:\s*기준)?\s*\)"
    gpa = re.fullmatch(
        _ACADEMIC_CONTEXT
        + r"\s*(?:평균\s*)?(?:평점(?:\s*평균)?|GPA)\s*"
        + "(?:"
        + scale
        + r"\s*)?(\d(?:\.\d{1,3})?)\s*(?:점\s*)?"
        + _OPERATOR
        + r"\s*(?:"
        + scale
        + ")?",
        text,
        re.I,
    )
    if gpa:
        period, leading_scale, value, op, trailing_scale = gpa.groups()
        if leading_scale and trailing_scale:
            return None
        result = {
            "kind": "gpa",
            "period": _ACADEMIC_PERIODS["".join(period.split())],
            "op": _COMPARISONS[op],
            "value": value,
        }
        if stated_scale := leading_scale or trailing_scale:
            result["scale"] = stated_scale
        return result
    credits = re.fullmatch(
        _ACADEMIC_CONTEXT
        + r"\s*(?:이수\s*학점\s*)?(\d{1,3})\s*학점\s*"
        + _OPERATOR
        + r"(?:\s*(?:을\s*)?이수(?:한(?:\s*학생)?|자)?)?",
        text,
    )
    if credits:
        return {
            "kind": "credits",
            "period": _ACADEMIC_PERIODS["".join(credits[1].split())],
            "op": _COMPARISONS[credits[3]],
            "value": int(credits[2]),
        }
    aid = re.fullmatch(
        _TERM + r"(?:학자금\s*지원\s*구간\s*)?(\d{1,2})\s*구간\s*" + _OPERATOR + r"(?:인\s*학생)?",
        text,
    )
    if aid:
        result = {"kind": "aid_bracket", "op": _COMPARISONS[aid[4]], "value": int(aid[3])}
        if aid[1]:
            result["term"] = f"{aid[1]}-{aid[2]}"
        return result
    award = re.fullmatch(
        _TERM + r"(?:다른|타)\s*(생활비|등록금)(?:성)?\s*장학금(?:을\s*받는\s*학생|\s*수혜자)",
        text,
    )
    if award:
        result = {
            "kind": "prior_award_type",
            "value": {"생활비": "living", "등록금": "tuition"}[award[3]],
        }
        if award[1]:
            result["term"] = f"{award[1]}-{award[2]}"
        return result
    return None


_REFERENCE_DATE = re.compile(
    r"(?:(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일|(\d{4})([-.])\s*(\d{1,2})\5\s*(\d{1,2})\.?)"
    r"\s*(?:현재|기준)\s*[,，]?\s*"
)
# A full province/city/district path can span three words. Validate the captured
# label against the offline hierarchy before treating it as an eligibility rule.
_REGION = r"(?P<region>[가-힣]{1,14}(?:\s+[가-힣]{1,14}){0,2})"


def _dated_condition(text):
    as_of = None
    if when := _REFERENCE_DATE.match(text):
        y, m, d = when.group(1, 2, 3) if when[1] else when.group(4, 6, 7)
        try:
            as_of = date(int(y), int(m), int(d)).isoformat()
        except ValueError:
            return None
        text = text[when.end() :]
    if age := re.fullmatch(
        r"만\s*(\d{1,3})\s*세\s*" + _OPERATOR + r"(?:\s*(\d{1,3})\s*세\s*(이하))?", text
    ):
        if age[3] and age[2] != "이상":
            return None
        result = {"kind": "age", "value": int(age[1]), "op": _COMPARISONS[age[2]]}
        if age[3]:
            result.update(op="between", value=[int(age[1]), int(age[3])])
    elif registration := re.fullmatch(
        _REGION + r"에\s*주민등록(?:을\s*둔\s*(?:학생|자)|이\s*되어\s*있는\s*(?:학생|자))", text
    ):
        result = {
            "kind": "region",
            "value": registration["region"],
            "basis": "resident_registration",
        }
    elif current := re.fullmatch(
        r"현재\s*" + _REGION + r"에\s*(?:실)?거주(?:하는\s*(?:학생|자)|\s*중인\s*(?:학생|자))", text
    ):
        result = {"kind": "region", "value": current["region"], "basis": "current"}
    elif residence := re.fullmatch(
        _REGION
        + r"에\s*(?P<basis>주민등록을\s*두고\s*)?"
        + r"(?P<span>\d{1,3})\s*(?P<unit>년|개월)\s*"
        + _OPERATOR
        + r"\s*거주(?:한\s*학생|자|한\s*자)",
        text,
    ):
        result = {
            "kind": "residency_months",
            "region": residence["region"],
            "op": _COMPARISONS[residence[5]],
            "value": int(residence["span"]) * (12 if residence["unit"] == "년" else 1),
        }
        if residence["basis"]:
            result["basis"] = "resident_registration"
    else:
        return None
    if result["kind"] in {"region", "residency_months"}:
        field = "region" if result["kind"] == "residency_months" else "value"
        label = source_region_label(result[field])
        if label is None:
            return None
        result[field] = label
    if as_of:
        result["as_of"] = as_of
    return result


_SCHOOL_AFFILIATION = re.compile(
    r"(?:(?P<school>[가-힣A-Za-z0-9]{2,20}대학교)\s+)?"
    r"(?:(?P<campus>[가-힣A-Za-z0-9]{1,20}캠퍼스)\s+)?"
    r"(?:(?P<major>[가-힣A-Za-z0-9]{1,35}(?:학과|전공))\s*)?"
    r"(?P<student>재학생|휴학생|수료생|졸업생|졸업예정자|전공자)?"
)


def common_section(line: str) -> str | None:
    text = line.lstrip(_SECTION_MARKS)
    marker = _COMMON.match(text)
    return text[marker.end() :] if marker else None


def application_section(line: str) -> tuple[str, str] | None:
    """Recognize explicit program/track headings and their inline field, if any."""
    text = line.lstrip(_SECTION_MARKS)
    bracketed = text.startswith("[") and "]" in text
    if bracketed:
        headline, field = text[1:].split("]", 1)
        if _TRACK.fullmatch(headline.strip()):
            return headline.strip(), field.strip(" \t:：※")
    if not (marker := _TRACK.match(text)):
        return None
    label = marker["name"].strip()
    # Preserve the venue/program title where an explicitly numbered program has one.
    tail = text[marker.end() :].strip(" \t:：※")
    inline = _INLINE_FIELD.search(tail)
    if inline:
        extra = tail[: inline.start()].strip(" \t:：※|")
        field = tail[inline.end() :]
        if extra and label.startswith(("프로그램", "과정")):
            label += f" {extra}"
    else:
        field = ""
        if tail and label.startswith(("프로그램", "과정")):
            label += f" {tail}"
    return label[:140], field


def scoped_field(scope: str, field: str) -> str:
    label = unicodedata.normalize("NFKC", scope).casefold()
    return f"application_scope_{digest(''.join(label.split()))[:12]}_{field}"


def _condition(value: str) -> dict:
    def atom(kind, value):
        return {"kind": kind, "value": value}

    text = value.strip().rstrip(".").strip()
    if (
        parsed := explicit_condition(text, _academic_condition)
        or _academic_condition(text)
        or _dated_condition(text)
    ):
        return parsed
    if re.fullmatch(r"다자녀(?:\s*가구)?(?:에\s*해당하는\s*학생)?", text):
        return atom("multichild", True)
    if text in _ENROLLMENT:
        return atom("enrollment", _ENROLLMENT[text])
    if (
        m := re.fullmatch(
            r"(학부|대학원)?\s*([1-8])\s*[~～\-]\s*([1-8])\s*학년(?:\s*(재학생))?", text
        )
    ) and int(m[2]) <= int(m[3]):
        return conjunction(
            [
                *([atom("education_level", _LEVEL[m[1]])] if m[1] else []),
                atom("year_in", list(range(int(m[2]), int(m[3]) + 1))),
                *([atom("enrollment", "enrolled")] if m[4] else []),
            ]
        )
    if m := re.fullmatch(r"(학부|대학원)?\s*(재학생|휴학생|졸업생)", text):
        return (
            conjunction(
                [
                    atom("education_level", _LEVEL[m[1]]),
                    atom("enrollment", _ENROLLMENT[m[2]]),
                ]
            )
            if m[1]
            else atom("enrollment", _ENROLLMENT[m[2]])
        )
    if m := re.fullmatch(
        r"(?:(학부|대학원)\s*)?([1-8](?:\s*[,·/]\s*[1-8]){0,5})\s*학년(?:\s*(재학생))?",
        text,
    ):
        return conjunction(
            [
                *([atom("education_level", _LEVEL[m[1]])] if m[1] else []),
                atom("year_in", sorted({int(year) for year in re.findall(r"[1-8]", m[2])})),
                *([atom("enrollment", "enrolled")] if m[3] else []),
            ]
        )
    if m := _CERT.fullmatch(text):
        return atom("credential", m[1])
    if (m := _SCHOOL_AFFILIATION.fullmatch(text)) and any(m.group("school", "campus", "major")):
        conditions = []
        for field, kind in (
            ("school", "institution_name"),
            ("campus", "campus"),
            ("major", "major"),
        ):
            if m[field]:
                conditions.append(atom(kind, m[field]))
        if m["student"] in _ENROLLMENT:
            conditions.append(atom("enrollment", _ENROLLMENT[m["student"]]))
        if m["student"] != "전공자" or m["major"]:
            return conjunction(conditions)
    return atom("unparsed", text[:240])


def conjunction(conditions: list[dict]) -> dict:
    conditions = [
        item
        for rule in conditions
        for item in (rule["conditions"] if rule.get("operator") == "all" else [rule])
    ]
    if len(conditions) == 1:
        return conditions[0]
    return {"operator": "all", "conditions": conditions}


def condition_rule(value: str, depth: int = 0) -> dict:
    """Return a bounded, evaluable predicate or retain the unresolved source clause."""
    rule = _parse_rule(value, depth)
    try:
        return validate_rule(rule)
    except ValueError:
        return {"kind": "unparsed", "value": value[:240]}


def exclusion_rule(value: str) -> dict:
    """A labelled exclusion negates a positive group once; double negatives need review."""
    if re.search(r"제외|불가|아닌|다만|예외|미보유", value):
        return {"kind": "unparsed", "value": value[:240]}
    return {"operator": "not", "conditions": [condition_rule(value)]}


def mandatory_rule(eligibility_text, additional_text=None, excluded_text=None):
    rules = [condition_rule(eligibility_text)]
    if additional_text and additional_text != eligibility_text:
        rules.append(condition_rule(additional_text))
    if excluded_text:
        rules.append(exclusion_rule(excluded_text))
    return conjunction(rules)


def _parse_rule(value: str, depth: int) -> dict:
    text = unicodedata.normalize("NFKC", value).strip().strip(" .")
    unknown = {"kind": "unparsed", "value": text[:240]}
    if depth >= 6 or not text or len(text) > 750:
        return unknown
    # An exception may widen an exclusion. Only bind a simple, explicit
    # "X is excluded, except Y is allowed" pair; mixed scopes need review.
    if exception := re.fullmatch(
        r"(.+?)(?:은|는)\s+제외하되[,，]?\s+(.+?)(?:은|는)\s+(?:신청\s*)?허용", text
    ):
        excluded = _condition(exception[1])
        allowed = _condition(exception[2])
        if "unparsed" not in (excluded.get("kind"), allowed.get("kind")):
            return {
                "operator": "any",
                "conditions": [{"operator": "not", "conditions": [excluded]}, allowed],
            }
        return unknown
    if re.search(r"제외하되|(?:^|\s)단\s*[,，:]|다만|경우에만|아닌|미보유|…|\.\.\.", text):
        return unknown
    text = re.sub(r"^(?:대학(?:교)?\s+)", "", text)
    text = re.sub(r"(?:에\s*한함|만\s*(?:신청|지원)?\s*가능)$", "", text).strip()
    text = re.sub(r"(?<=[가-힣])이거나\s+", " 또는 ", text)
    text = re.sub(r"(이상|이하|초과|미만|\))이며\s+", r"\1 및 ", text)
    group = _STUDENT_GROUP.fullmatch(text)
    group_depth = None
    prefix_alternative = False
    parts, operators, opened = [], set(), 0
    cursor, start, first_close = 0, 0, None
    while cursor < len(text):
        if group and cursor == group.start("student"):
            group_depth = opened
        char = text[cursor]
        if char == "(":
            opened += 1
        elif char == ")":
            opened -= 1
            if opened < 0:
                return unknown
            if opened == 0 and first_close is None:
                first_close = cursor
        elif not opened and char.isspace() and (match := _CONNECTOR.match(text, cursor)):
            parts.append(text[start:cursor].strip())
            word = match.group().strip().casefold()
            operator = "any" if word in {"또는", "혹은", "or"} else "all"
            operators.add(operator)
            if group and cursor < group.start("student") and operator == "any":
                prefix_alternative = True
            cursor = start = match.end()
            continue
        cursor += 1
    if opened or len(parts) >= 8:
        return unknown
    if group and group_depth == 0:
        # The scope of an unbracketed alternative before "students among" is ambiguous.
        # A group inside parentheses is parsed only when its outer expression recurses.
        if prefix_alternative:
            return unknown
        head = text[: group.end("student")]
        subject = _condition(head)
        if subject.get("kind") != "unparsed":
            return conjunction([subject, _parse_rule(group["tail"], depth + 1)])
        prefix = group["prefix"] or ""
        if re.search(r"(?:또는|혹은|및|그리고|\bOR|\bAND)$", prefix, re.I):
            return unknown
        period = re.match(_ACADEMIC_CONTEXT, prefix)
        if period:
            prefix = re.sub(
                r"(\s및\s+)(?=\d{1,3}\s*학점)", lambda m: m[1] + period["period"] + " ", prefix
            )
        return conjunction(
            [
                {"kind": "enrollment", "value": _ENROLLMENT[group["student"]]},
                _parse_rule(prefix, depth + 1),
                _parse_rule(group["tail"], depth + 1),
            ]
        )
    if len(operators) > 1:
        return unknown
    exclusion = re.fullmatch(r"(.+?)(?:은|는)?\s+(?:제외|지원\s*불가)", text)
    if exclusion:
        if operators:
            # A trailing exclusion after an ungrouped list has ambiguous scope.
            return unknown
        predicate = _parse_rule(exclusion[1], depth + 1)
        return {"operator": "not", "conditions": [predicate]}
    if operators:
        parts.append(text[start:].strip())
        if not all(parts):
            return unknown
        return {
            "operator": operators.pop(),
            "conditions": [_parse_rule(part, depth + 1) for part in parts],
        }
    if text.startswith("(") and first_close == len(text) - 1:
        return _parse_rule(text[1:-1], depth + 1)
    return _condition(text)


def structured_evidence(field: dict, *, verified: bool = False) -> dict | None:
    if verified and (field.get("status") != EvidenceStatus.VERIFIED or not field.get("quote")):
        return None
    try:
        data = json.loads(field.get("value") or "")
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def review_application_dates(fields: dict) -> dict:
    """접수 종료가 시작보다 앞서면 원래 인용을 보존하고 두 날짜의 사용을 유보한다."""
    start = fields.get("starts_at", {})
    end = fields.get("deadline_at", {})
    if not all(f.get("status") == EvidenceStatus.VERIFIED for f in (start, end)):
        return fields
    bounds = []
    both_timed = start.get("precision") == end.get("precision") == "datetime"
    for field in (start, end):
        precision = field.get("precision")
        value = iso(field.get("value"), precision)
        if not value or precision not in {"date", "datetime"}:
            return fields
        if precision == "date":
            bounds.append(date.fromisoformat(value))
        else:
            stamp = datetime.fromisoformat(value)
            bounds.append(stamp if both_timed else stamp.astimezone(KST).date())
    if bounds[0] <= bounds[1]:
        return fields
    conflict = {"status": EvidenceStatus.CONFLICT, "review_reason": "application_end_before_start"}
    return fields | {"starts_at": start | conflict, "deadline_at": end | conflict}


def application_tracks(evidence: dict) -> list[dict]:
    tracks = {}
    for name, field in evidence.items():
        if not name.startswith("application_scope_") or "_alternative_" in name:
            continue
        if not (data := structured_evidence(field)):
            continue
        label = data.get("scope")
        kind = data.get("field")
        if (
            not isinstance(label, str)
            or not isinstance(kind, str)
            or "value" not in data
            or name != scoped_field(label, kind)
        ):
            continue
        verified_field = field | {"value": data["value"], "precision": data.get("precision")}
        tracks.setdefault(label, {"label": label, "fields": {}})["fields"][kind] = verified_field
    for track in tracks.values():
        track["fields"] = review_application_dates(track["fields"])
    return list(tracks.values())
