"""Conservative structure for application tracks and Korean eligibility clauses."""

import json
import re
import unicodedata

from .core import EvidenceStatus, digest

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
_COMPARISONS = {"이상": "gte", "이하": "lte"}
_STUDENT_GROUP = re.compile(
    r"^(?:(?P<prefix>.+?)\s+)?(?P<student>재학생|휴학생|졸업생|졸업예정자|수료생)\s+중\s+(?P<tail>.+)$"
)


def _academic_condition(text):
    gpa = re.fullmatch(
        _ACADEMIC_CONTEXT
        + r"\s*(?:평균\s*)?(?:평점|GPA)\s*(?:\((?P<scale>\d(?:\.\d{1,2})?)\s*만점(?:\s*기준)?\)\s*)?"
        r"(?P<value>\d(?:\.\d{1,3})?)\s*(?P<op>이상|이하)",
        text,
    )
    credits = re.fullmatch(
        _ACADEMIC_CONTEXT
        + r"\s*(?:이수\s*학점\s*)?(\d{1,3})\s*학점\s*(이상|이하)(?:을\s*이수한|\s*이수)?",
        text,
    )
    if gpa:
        result = {
            "kind": "gpa",
            "period": _ACADEMIC_PERIODS["".join(gpa["period"].split())],
            "op": _COMPARISONS[gpa["op"]],
            "value": gpa["value"],
        }
        if gpa["scale"]:
            result["scale"] = gpa["scale"]
        return result
    if credits:
        return {
            "kind": "credits",
            "period": _ACADEMIC_PERIODS["".join(credits["period"].split())],
            "op": _COMPARISONS[credits[3]],
            "value": int(credits[2]),
        }
    aid = re.fullmatch(
        r"(?:(20\d{2})\s*학년도?\s*([12])\s*학기\s*)?학자금\s*지원\s*구간\s*(\d{1,2})\s*구간\s*(이상|이하)",
        text,
    )
    if aid:
        result = {"kind": "aid_bracket", "op": _COMPARISONS[aid[4]], "value": int(aid[3])}
        if aid[1]:
            result["term"] = f"{aid[1]}-{aid[2]}"
        return result
    return None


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
    if academic := _academic_condition(text):
        return academic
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
    if m := re.fullmatch(r"([가-힣A-Za-z0-9 -]{2,45}(?:전공|학과))\s*(?:재학생|전공자)", text):
        kind = "major"
        name = re.sub(r"(?:전공|학과)$", "", m[1]).strip()
        return (
            conjunction([atom(kind, name), atom("enrollment", "enrolled")])
            if text.endswith("재학생")
            else atom(kind, name)
        )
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
    """Parse explicit connectors. Preserve ambiguous prose and exclusion clauses for review."""
    text = unicodedata.normalize("NFKC", value).strip().strip(" .")
    unknown = {"kind": "unparsed", "value": text[:240]}
    if depth >= 6 or not text or len(text) > 750:
        return unknown
    # An exception changes the effect of the whole sentence.
    if re.search(r"제외|불가|미만|단\s*[,，:]|다만|경우에만|아닌|미보유|…|\.\.\.", text):
        return unknown
    text = re.sub(r"^(?:대학(?:교)?\s+)", "", text)
    text = re.sub(r"(?:에\s*한함|만\s*(?:신청|지원)?\s*가능)$", "", text).strip()
    text = re.sub(r"(?<=[가-힣])이거나\s+", " 또는 ", text)
    if group := _STUDENT_GROUP.fullmatch(text):
        prefix = group["prefix"]
        rules = [{"kind": "enrollment", "value": _ENROLLMENT[group["student"]]}]
        if prefix:
            prefix = re.sub(r"(이상|이하)이며\s+", r"\1 및 ", prefix)
            period = re.match(_ACADEMIC_CONTEXT, prefix)
            if period:
                prefix = re.sub(
                    r"(\s및\s+)(?=\d{1,3}\s*학점)",
                    lambda m: m[1] + period["period"] + " ",
                    prefix,
                )
            rules.append(condition_rule(prefix, depth + 1))
        return conjunction([*rules, condition_rule(group["tail"], depth + 1)])
    parts, operators, opened = [], set(), 0
    cursor, start, first_close = 0, 0, None
    while cursor < len(text):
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
            operators.add("any" if word in {"또는", "혹은", "or"} else "all")
            cursor = start = match.end()
            continue
        cursor += 1
    if opened or len(operators) > 1 or len(parts) >= 8:
        return unknown
    if operators:
        parts.append(text[start:].strip())
        if not all(parts):
            return unknown
        return {
            "operator": operators.pop(),
            "conditions": [condition_rule(part, depth + 1) for part in parts],
        }
    if text.startswith("(") and first_close == len(text) - 1:
        return condition_rule(text[1:-1], depth + 1)
    return _condition(text)


def structured_evidence(field: dict, *, verified: bool = False) -> dict | None:
    if verified and (field.get("status") != EvidenceStatus.VERIFIED or not field.get("quote")):
        return None
    try:
        data = json.loads(field.get("value") or "")
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def application_tracks(evidence: dict) -> list[dict]:
    tracks = {}
    for name, field in evidence.items():
        if not name.startswith("application_scope_") or "_alternative_" in name:
            continue
        if not (data := structured_evidence(field)):
            continue
        label = data.get("scope")
        kind = data.get("field")
        if not isinstance(label, str) or not isinstance(kind, str) or "value" not in data:
            continue
        verified_field = field | {"value": data["value"], "precision": data.get("precision")}
        tracks.setdefault(label, {"label": label, "fields": {}})["fields"][kind] = verified_field
    return list(tracks.values())
