"""Interpret complete, explicitly qualified Korean eligibility clauses."""

import re

_OP = {"이상": "gte", "이하": "lte", "이내": "lte", "초과": "gt", "미만": "lt"}
_NUMBER = r"\d{1,4}(?:\.\d{1,3})?"
_TERM = r"(?P<year>20\d{2})\s*(?:학년도?|년|[-.])\s*(?P<semester>[12])\s*학기"
_PERIOD = r"(?P<period>직전\s*학기|누적|전체\s*학년|전\s*학년)"
_TERM_KINDS = {
    "gpa",
    "credits",
    "percentile",
    "score_100",
    "aid_bracket",
    "completed_semesters",
    "registered_semesters",
    "entry_type",
    "regular_semester_exceeded",
    "work_study_status",
    "prior_award",
}
_FIXED = {
    "대한민국 국적": ("citizenship", "KR"),
    "대한민국 국적자": ("citizenship", "KR"),
    "대한민국 국적 소지자": ("citizenship", "KR"),
    "대한민국 국적을 소지한 자": ("citizenship", "KR"),
    "한국 국적 보유자": ("citizenship", "KR"),
    "등록 장애인": ("disability_registered", True),
    "등록장애인": ("disability_registered", True),
    "장애인 등록자": ("disability_registered", True),
    "정규학기 초과자": ("regular_semester_exceeded", True),
    "신입생": ("entry_type", "freshman"),
    "편입생": ("entry_type", "transfer"),
    "재입학생": ("entry_type", "readmitted"),
    "국가근로장학금 신청자": ("work_study_status", "applied"),
    "국가근로장학금 선발자": ("work_study_status", "selected"),
    "국가근로장학금 참여자": ("work_study_status", "participating"),
    "국가근로장학금 미참여자": ("work_study_status", "not_participating"),
    "자영업자": ("employment_status", "self_employed"),
    "미취업자": ("employment_status", "unemployed"),
    "취업자": ("employment_status", "employed"),
}


def _quantity(text, unit, *, integer=False):
    number = r"\d{1,3}" if integer else _NUMBER
    suffix = rf"\s*(?:{unit})?\s*" if unit else r"\s*"
    lower = rf"(?P<lower>{number}){suffix}"
    upper = rf"(?P<upper>{number}){suffix}"
    exact_range = re.fullmatch(
        lower + r"(?:[~～∼-]|이상\s*(?:부터\s*)?)" + upper + r"(이하|이내)?", text
    )
    if exact_range:
        # The second endpoint has to be expressly closed after a comparator.
        if "이상" in text and not exact_range[3]:
            return None
        values = [exact_range["lower"], exact_range["upper"]]
        return {"op": "between", "value": [int(x) for x in values] if integer else values}
    if match := re.fullmatch(lower + r"(이상|이하|이내|초과|미만)", text):
        val = match["lower"]
        return {"op": _OP[match[2]], "value": int(val) if integer else val}
    return None


def _structured_condition(text):
    if match := re.fullmatch(
        r"(?:교육기관|학교)\s*유형\s*[:：]\s*(대학교|전문대학|대학원|고등학교)", text
    ):
        kinds = {
            "대학교": "university",
            "전문대학": "junior_college",
            "대학원": "graduate_school",
            "고등학교": "high_school",
        }
        return {"kind": "institution_type", "value": kinds[match[1]]}
    if match := re.fullmatch(
        r"([가-힣A-Za-z0-9][가-힣A-Za-z0-9 +#.-]{0,39}?)\s+분야\s+경력\s*(\d{1,3})\s*(년|개월)\s*(이상|이하|미만|초과)",
        text,
    ):
        return {
            "kind": "work_experience_months",
            "domain": match[1],
            "op": _OP[match[4]],
            "value": int(match[2]) * (12 if match[3] == "년" else 1),
        }
    if match := re.fullmatch(r"대상\s*학기\s*[:：]\s*" + _TERM, text):
        return {"kind": "academic_term", "value": f"{match['year']}-{match['semester']}"}
    if text in _FIXED:
        kind, value = _FIXED[text]
        return {"kind": kind, "value": value}
    if match := re.fullmatch(
        r"(?:한국장학재단\s*)?(?:학자금\s*지원\s*구간|소득\s*분위)\s*(.+)", text
    ):
        bound = _quantity(match[1], "구간|분위", integer=True)
        return {"kind": "aid_bracket", **bound} if bound else None
    if match := re.fullmatch(
        _PERIOD
        + r"\s*(?:기준\s*)?(백분위(?:\s*(?:점수|성적))?|100\s*점\s*만점(?:\s*(?:환산\s*)?(?:점수|성적))?)\s*(.+)",
        text,
    ):
        bound = _quantity(match[3], "점")
        if bound:
            return {
                "kind": "percentile" if match[2].startswith("백분위") else "score_100",
                "period": "previous_term" if match[1].startswith("직전") else "cumulative",
                **bound,
            }
    if match := re.fullmatch(
        _PERIOD
        + r"\s*(?:평점(?:\s*평균)?|GPA)\s*(\d(?:\.\d{1,3})?)/([1-9](?:\.\d{1,2})?)\s*(이상|이하|미만|초과)",
        text,
        re.I,
    ):
        return {
            "kind": "gpa",
            "period": "previous_term" if match[1].startswith("직전") else "cumulative",
            "value": match[2],
            "scale": match[3],
            "op": _OP[match[4]],
        }
    if (match := re.fullmatch(r"(등록|이수|수료)\s*학기\s*수\s*[:：]?\s*(.+)", text)) and (
        bound := _quantity(match[2], "학기", integer=True)
    ):
        return {
            "kind": "registered_semesters" if match[1] == "등록" else "completed_semesters",
            **bound,
        }
    if match := re.fullmatch(
        r"(학과장|학과|학교장|소속 기관장)(?:의)?\s*추천(?:을\s*받은\s*(?:자|학생)|\s*필수)?", text
    ):
        return {"kind": "nomination", "value": match[1]}
    # Unquoted course titles containing qualifications or alternatives need human review.
    if (
        match := re.fullmatch(
            r"([가-힣A-Za-z0-9][가-힣A-Za-z0-9 -]{0,50}\s+(?:직무교육|직업교육|전문교육))\s*(?:이수자|수료자|이수\s*필수)",
            text,
        )
    ) and not re.search(
        r"또는|혹은|예외|다만|이상|이하|시간|미이수|면제|선택|우대|필수|(?:^| )및 ", match[1]
    ):
        return {"kind": "training", "value": match[1]}
    # A compact program name is required. Category-wide bans use prior_award_type.
    if (
        match := re.fullmatch(r"([가-힣A-Za-z0-9]{2,28}장학금)\s*(?:수혜자|수령자)", text)
    ) and not re.search(
        r"^(?:다른|기타|다수|교내|교외|생활비|등록금|전체|모든|중복|타기관|타대학)", match[1]
    ):
        return {"kind": "prior_award", "value": match[1]}
    if match := re.fullmatch(r"(학과장|지도교수|학교장|기관장)\s*추천서\s*(?:필수|소지자)", text):
        return {"kind": "reference", "value": match[1]}
    if match := re.fullmatch(
        r"근무\s*가능\s*기간\s*[:：]\s*(20\d{2}-\d{2}-\d{2})\s*[~～]\s*(20\d{2}-\d{2}-\d{2})\s*(?:전\s*기간|전체)\s*필수",
        text,
    ):
        return {"kind": "work_period", "value": {"start": match[1], "end": match[2]}}
    if match := re.fullmatch(r"(TOEIC|토익)\s*(\d{1,3})\s*점\s*(이상|이하|미만|초과)", text, re.I):
        return {
            "kind": "language_score",
            "test": "TOEIC",
            "value": int(match[2]),
            "op": _OP[match[3]],
        }
    return None


def explicit_condition(text, academic_condition):
    """Read either the one named term or no term. Never infer one from a deadline."""
    cleaned = text.strip()
    # These are grammatical endings of a complete positive predicate. Do not
    # strip modifiers, exceptions, an unbalanced parenthesis, or a second clause.
    cleaned = re.sub(
        r"(이상|이하|미만|초과|이내|\d+\s*구간)\s*인\s*(?:자|사람|학생)$", r"\1", cleaned
    )
    cleaned = re.sub(
        r"^\(\s*(직전\s*학기|누적|20\d{2}\s*(?:학년도?|년|[-.])\s*[12]\s*학기)\s*(?:기준)?\s*\)\s*",
        r"\1 ",
        cleaned,
    )
    leading = re.match(_TERM + r"\s*(?:기준\s*)?[,，:]?\s*", cleaned)
    trailing = re.search(r"\(\s*" + _TERM + r"\s*(?:기준)?\s*\)$", cleaned)
    if leading and trailing:
        return None
    if leading:
        cleaned = cleaned[leading.end() :].strip()
    elif trailing:
        cleaned = cleaned[: trailing.start()].strip()
    rule = _structured_condition(cleaned)
    if rule is None and (
        credits := re.fullmatch(
            _PERIOD + r"\s*(?:기준\s*)?(?:(?:취득|이수)\s*학점\s*)?"
            r"(\d{1,3})\s*학점\s*(이상|이하|미만|초과)"
            r"(?:\s*(?:취득|이수)(?:한\s*(?:자|학생))?)?",
            cleaned,
        )
    ):
        rule = {
            "kind": "credits",
            "period": "previous_term" if credits[1].startswith("직전") else "cumulative",
            "value": int(credits[2]),
            "op": _OP[credits[3]],
        }
    if rule is None and (leading or trailing or cleaned != text):
        rule = academic_condition(cleaned)
    if rule and (term := leading or trailing):
        if rule["kind"] not in _TERM_KINDS:
            return None
        rule["term"] = f"{term['year']}-{term['semester']}"
    return rule


def corroborated_interval(text):
    """Independent endpoint witness for an otherwise unparsed, fully labelled range."""
    match = re.fullmatch(
        r"(?:" + _TERM + r"\s*)?학자금\s*지원\s*구간\s*범위\s*[:：]\s*"
        r"하한\s*(\d{1,2})\s*구간\s*[,，]\s*상한\s*(\d{1,2})\s*구간"
        r"\s*\(\s*양\s*끝\s*포함\s*\)",
        text,
    )
    if not match:
        return None
    low, high = (int(x) for x in match.group(3, 4))
    if not 0 <= low <= high <= 10:
        return None
    rule = {"kind": "aid_bracket", "op": "between", "value": [low, high]}
    if match["year"]:
        rule["term"] = f"{match['year']}-{match['semester']}"
    return rule
