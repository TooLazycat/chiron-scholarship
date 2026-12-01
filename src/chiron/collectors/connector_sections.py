"""Bound numbered sections in single-paragraph Korean notice transcripts."""

import re
from collections import Counter
from dataclasses import dataclass

from .office_rows import DocumentLine

# Administrative headings must have a leading ordinal and a word boundary.
HEAD = re.compile(
    r"(?<!\S)(?P<number>[1-9]\d?)\.\s+(?P<heading>"
    r"(?:지원|신청|선발)\s*(?:대상(?:자)?|자격(?:\s*요건)?|기준|요건)|자격\s*(?:기준|요건)|대상자|"
    r"(?:접수|신청|제출)\s*(?:기한|기간|마감)|"
    r"(?:대학|학교)?\s*(?:추천|선발|모집)\s*인원|장학\s*금액|장학금\s*(?:액수|규모)|"
    r"장학생\s*혜택|지원\s*(?:금액|내용)|(?:선발|신청|모집|전형)\s*(?:결과|일정|방법|절차)|"
    r"제출\s*서류|유의\s*사항|접수처|문의(?:처|사항))(?=[\s:：(（\[]|$)"
)
ELIGIBILITY = re.compile(
    r"^(?:자격\s*(?:기준|요건)|대상자|(?:지원|신청|선발)\s*(?:대상(?:자)?|자격(?:\s*요건)?|요건|기준))$"
)
WINDOW = re.compile(r"^(?:신청|접수)\s*(?:기간|기한|마감)$")
AMOUNT = re.compile(r"^(?:장학\s*금액|지원\s*금액)$")
SIMPLE_AMOUNT = re.compile(
    r"(?:(?:1인(?:당)?|인당|각|학기당|연간)\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)\s*만?\s*원"
    r"(?:\s*[(（]\s*※?\s*(?:등록금성|생활비성)\s*(?:장학금)?\s*[)）])?"
)
AMBIGUOUS_SCOPE = re.compile(
    r"(?:전형|트랙|프로그램|사업|유형)별|(?:전형|트랙|프로그램)\s*[AB](?![A-Za-z])|[AB]\s*(?:전형|형|트랙|프로그램)"
)
CONTACT = re.compile(
    r"접수처|문의처|우편\s*번호|비밀번호|\[연락처 생략\]|[\w.+-]+@[\w.-]+|"
    r"(?<!\d)0\d{1,2}[- )]+\d{3,4}-\d{4}(?!\d)"
)
OTHER_DATES = re.compile(r"면접|심사\s*일|선발\s*(?:결과|발표)|지급\s*일|(?:정정|연장)\s*전")


@dataclass(frozen=True, slots=True)
class Section:
    role: str
    raw: str
    line: DocumentLine


def numbered_sections(line: DocumentLine) -> list[Section] | None:
    """None denotes ordinary text. An empty list denotes an ambiguous numbered outline."""
    text = line.text
    if line.review or line.table or len(text) > 24_000:
        return None
    headings = list(HEAD.finditer(text))
    numbers = [int(m["number"]) for m in headings]
    if len(numbers) < 3:
        return None
    if numbers != sorted(set(numbers)) or AMBIGUOUS_SCOPE.search(text):
        return []
    sections = []
    for index, head in enumerate(headings[:-1]):
        # Without the immediately subsequent ordinal, the end of this field is uncertain.
        if numbers[index + 1] != numbers[index] + 1:
            continue
        start = head.start()
        end = headings[index + 1].start()
        while end > start and text[end - 1].isspace():
            end -= 1
        quote = text[start:end]
        raw = text[head.end() : end].lstrip(" :：")
        if not raw or len(quote) > 1000 or CONTACT.search(quote):
            continue
        name = head["heading"]
        if ELIGIBILITY.fullmatch(name) and re.sub(r"\s+", "", name) != "선발기준":
            role = "eligibility"
        elif WINDOW.fullmatch(name):
            # A short year is not enough to establish a century. Do not use the current year.
            if OTHER_DATES.search(raw) or re.search(
                r"(?<!\d)\d{2}\.\s*\d{1,2}\.\s*\d{1,2}(?!\d)", raw
            ):
                continue
            role = "window" if name.endswith("기간") else "deadline_at"
        elif AMOUNT.fullmatch(name) and SIMPLE_AMOUNT.fullmatch(raw):
            role = "support_amount"
        else:
            continue
        locator = f"{line.locator}, normalized chars {start}:{end}"
        sections.append(Section(role, raw, DocumentLine(locator, quote)))
    occurrences = Counter(section.role for section in sections)
    return [section for section in sections if occurrences[section.role] == 1]
