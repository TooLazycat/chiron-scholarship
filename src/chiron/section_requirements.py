"""Partial requirements from a bounded publisher section, with source-bound necessary clauses."""

import json
import re
from dataclasses import replace
from itertools import pairwise

from .collectors.eligibility_excerpts import CONTACT
from .core import Evidence, EvidenceStatus, canonical_url, digest, json_text
from .eligibility import evaluate_rule, validate_rule
from .notice_semantics import condition_rule, conjunction, structured_evidence

METHOD = "detail-partial-section"
PREFIX = "section_clause_"
SCOPE = "section_qualification_scope"
_SCOPE_VERSION = 2
_HEADING = re.compile(
    r"(?P<own>\(자체\)\s*)?(?P<common>공통\s*)?(?:(?:지원|신청|선발|추천)\s*(?:자격|요건|대상)|자격\s*요건)"
    r"(?:\s*요건)?\s*[:：]?\s*(?P<all>[※(]?\s*(?:다음|아래)(?:의)?\s*(?P<count>(?:두|세|네|[2-4])\s*가지\s*)?(?:자격|조건|요건)"
    r"(?:을|를)?\s*(?:모두|전부)\s*(?:충족|만족)(?:해?야|하여야|해야|하는)?\s*(?:함|합니다|(?P<audience>(?:학부|대학원)\s*재학생)|학생)?\s*[)]?)?"
)
_END = re.compile(
    r"(?:\d{1,2}[.)]\s*)?(?:\(자체\)\s*)?(?:접수\s*방법|선발\s*기준|제출\s*서류|필요\s*서류|구비\s*서류|신청\s*(?:방법|내용|기간)|선발\s*인원|장학\s*금액)"
    r"(?:\s*[:：(※].*)?$"
)
_WIDENING = re.compile(
    r"예외|다만|(?:^|\s)단\s*[,，:]|미적용|면제|완화|대체|갈음|특례|불문|상관없|관계없이|"
    r"무관|별도\s*(?:심사|기준)|인정(?!보)|지원\s*가능|신청\s*가능|지원할\s*수|신청할\s*수|"
    r"가능(?:함|하다|합니다)|포함(?:된다|함|한다)|미충족|충족하지\s*않|해당하지\s*않아도|"
    r"한하여|유예|그럼에도|불구하고|또는|혹은|이거나|중\s*(?:어느|하나|택)|대신|"
    r"않아도|없어도|부족해도|미달해도|여부와|무방|허용|상당하는|동등한|이외에도|가운데|무관하게|"
    r"적용(?:하지|하지\s*않|되지|할\s*필요|\s*안)|필요(?:하지|\s*없)|필수가?\s*아니|제외하고\s*심사|"
    r"선택적|충족한?\s*(?:것|것으로)\s*간주|당연\s*선발|자동\s*선발|상관\s*없이"
)
_AWARD_NOTE = re.compile(
    r"(?:단\s*[,，]\s*)?(?:(?:국가장학금|교내\s*(?:성적우수)?장학금|근로(?:성)?(?:\s*장학금)?|"
    r"봉사(?:장학금)?)(?:\s*(?:및|,|등|와|과)\s*)?\s*)+\s*(?:수혜자(?:는|도)?\s*)?"
    r"(?:예외|지원\s*가능\s*\(중복\s*수혜\s*가능\))"
)
_EXTERNAL = re.compile(r"첨부|붙임|별첨|별표|별지|공고문|시행\s*지침")
_FORM_ONLY = re.compile(
    r"(?:[가-힣0-9 ·]{0,28}(?:추천서|원서|계획서|신청서|동의서)\s*\d*부?\s*[【(\[]\s*"
    r"붙임\s*\d+\s*(?:참고)?\s*[】)\]](?:\s*참고|\s*※\s*인적사항만\s*작성\s*후\s*제출)?"
    r"|[가-힣 ]{1,20}(?:제출|작성)\s*양식\s*[(:：]\s*붙임\s*\d+\)?)"
)
# An unmarked sentence can amend a preceding section just as a footnote can.
_QUALIFICATION_SUBJECT = re.compile(
    r"요건|자격(?!상실)|학점|학업\s*성적|평점|백분위|지원\s*구간|지원\s*기준|"
    r"심사\s*(?:생략|제외)|특별\s*추천|재량|적용받|위\s*(?:조건|기준)|상기\s*(?:조건|기준)"
)
_DOCUMENT_NOTE = re.compile(
    r"(?:(?:원본|사본)\s*)?(?:서류|신청서|증명서)(?:를|을)?\s*"
    r"(?:제출|첨부)(?:하세요|해\s*주세요|하시기\s*바랍니다)?[.]?|"
    r"(?:성적|재학|졸업)\s*증명서\s*(?:\d+\s*부|\(제출\s*생략\s*가능\))?|"
    r"학자금\s*지원구간\s*통지서\s*(?:\d+\s*부)?\s*(?:[※(]\s*"
    r"(?:한국장학재단\s*)?20\d{2}\s*(?:학년도|년|-)?\s*[12]\s*학기\s*(?:자료\s*)?기준\s*\)?)?"
)
# A quota note may rank already-nominated candidates if nominations exceed
# the stated cap. Bind both the trigger and the ranking action to that scope.
_QUOTA_RANKING_NOTE = re.compile(
    r"(?:\([가-힣→ ]+\)\s*)?(?:추천|선발)\s*인원\s*[:：]\s*\d+\s*명\s*"
    r"(?:\([가-힣]+별\s*\d+\s*명\s*추천\s*가능\))?\s*※\s*"
    r"(?:추천|선발)\s*인원이\s*\d+\s*명을\s*초과할\s*(?:시|경우),?\s*"
    r"(?:[가-힣]{1,8}\s*)?(?:자체\s*)?선발\s*기준\("
    r"(?:(?:(?:직전\s*학기|누적|총)\s*)?(?:평점평균|취득학점|백분위)(?:,\s*|\s*등)?\s*)+"
    r"\)에\s*따라\s*선발"
)
_UNKNOWN = "unparsed"


def _unknown(text):
    return {"kind": _UNKNOWN, "value": text[:240]}


def _typed(rule):
    return (
        any(_typed(x) for x in rule["conditions"])
        if "operator" in rule
        else rule["kind"] != _UNKNOWN
    )


def _known(rule):
    return (
        all(_known(x) for x in rule["conditions"])
        if "operator" in rule
        else rule["kind"] != _UNKNOWN
    )


_CREDIT_EXCLUSION = re.compile(
    r"(직전\s*학기|누적)\s*(\d{1,3})\s*학점\s*(미만|이하|초과|이상)\s*"
    r"이수자는\s*(?:지원|신청)(?:할\s*수\s*없음|\s*불가)"
)
# A publisher may print a second score in parentheses without giving the
# conversion scale. Recover only the explicitly labelled primary measure.
_GRADE_WITH_EQUIVALENT = re.compile(
    r"(직전\s*학기|누적)\s*(?:성적\s*기준\s*)?"
    r"(?:(?:평점\s*평균(?:이)?\s*(?P<gpa>\d(?:\.\d{1,2})?)\s*"
    r"\(\s*백분위\s*\d{1,3}\s*점\s*\))|(?:백분위(?:\s*환산점)?\s*"
    r"(?P<percentile>\d{1,3}(?:\.\d+)?)\s*점\s*\(\s*평점\s*평균\s*\d(?:\.\d{1,2})?\s*\)))"
    r"\s*(?P<op>이상|초과|미만|이하)(?:인\s*(?P<student>재학생))?"
)


def _grade_with_equivalent(text):
    if not (m := _GRADE_WITH_EQUIVALENT.fullmatch(text)):
        return None
    measure = f"평점평균 {m['gpa']}" if m["gpa"] else f"백분위 {m['percentile']}점"
    grade = condition_rule(f"{m[1]} {measure} {m['op']}")
    if not _known(grade):
        return None
    return conjunction([grade, condition_rule(m["student"])]) if m["student"] else grade


# A provisional financial-aid assessment can substitute a separately named
# term only if the issuer names both terms and explicitly permits the switch.
_AID_TERM = r"(20\d{2})\s*(?:학년도|년|-)\s*([12])\s*학기"
_AID_LABEL = r"학자금\s*지원\s*구간"
_PENDING_AID = re.compile(
    rf"{_AID_TERM}\s*{_AID_LABEL}\s*(?P<pending>산정\s*중)인\s*(?:자|학생)에\s*한하여"
    rf"\s*[,，]?\s*{_AID_TERM}\s*{_AID_LABEL}(?:을|를)?\s*인정"
)


def _aid_alternative(primary, note):
    if not (match := _PENDING_AID.fullmatch(note)):
        return None
    rule = condition_rule(primary)
    if rule.get("kind") != "aid_bracket":
        return None
    current = f"{match[1]}-{match[2]}"
    alternate = f"{match[4]}-{match[5]}"
    if rule.get("term") != current or alternate >= current:
        return None
    pending = _unknown(note[: match.end("pending")])
    return {
        "operator": "any",
        "conditions": [rule, conjunction([pending, {**rule, "term": alternate}])],
    }


def _clause(text):
    """Recognize whole predicates. A projected conjunct always retains its unparsed remainder."""
    t = text.strip()
    # A literal two-cell Markdown row still has an explicit label. A grade row
    # with exceptions or a flattened table never receives a deciding predicate.
    if t.startswith("|"):
        cells = [v.strip() for v in t.strip("|").split("|")]
        if len(cells) != 2 or cells[0] not in {"소득", "소득 요건", "학업성적"}:
            return _unknown(t)
        t = cells[1]
    if "※" in t:
        primary, _, note = t.partition("※")
        if alternate := _aid_alternative(primary.strip(), note.strip()):
            return alternate
    # A stated application, selection or participation is a distinct status.
    work_study = re.fullmatch(
        rf"(?:한국장학재단에서\s*)?{_AID_TERM}\s*국가근로장학금(?:을|에)?\s*"
        r"(신청한|선발된|참여 중인)\s*(재학생|휴학생)",
        t,
    )
    if work_study:
        status = {"신청한": "신청자", "선발된": "선발자", "참여 중인": "참여자"}[work_study[3]]
        requirement = condition_rule(f"{work_study[1]}-{work_study[2]}학기 국가근로장학금 {status}")
        return conjunction([requirement, condition_rule(work_study[4])])
    # “X인 학생 중 … 소득이 N분위 이하인 학생” restricts a pool. The
    # antecedent may name a different academic measure with an unknown scale.
    income = re.fullmatch(
        r"(?P<pool>[^※|:：;]{1,220}학생)\s+중\s+(?:한국장학재단\s*)?"
        r"소득\s*조사\s*결과\s*소득이\s*(?P<bound>\d{1,2}\s*분위\s*(?:이상|이하|초과|미만))"
        r"인\s*(?:학생|자)",
        t,
    )
    if income and not (_WIDENING.search(t) or re.search(r"제외|우대|우선|선호|택일|선택", t)):
        return conjunction(
            [_unknown(income["pool"]), condition_rule("소득분위 " + income["bound"])]
        )
    current_student = re.fullmatch(
        r"(?:(?P<country>대한민국 국적자)로\s+)?"
        r"(?P<registration>(?:20\d{2}(?:학년도|년도|년)(?:\s*[12]학기)?\s*)?"
        r"(?:정규\s*(?:학기|등록)\s*)?)재학생",
        t,
    )
    if current_student and current_student["registration"]:
        criteria = [
            {"kind": "enrollment", "value": "enrolled"},
            _unknown(current_student["registration"].strip()),
        ]
        if current_student["country"]:
            criteria.insert(0, condition_rule(current_student["country"]))
        return conjunction(criteria)
    # An identified year/status does not determine which majors qualify.
    cohort = re.fullmatch(
        r"(?P<major>[^()|:：]{1,120}(?:관련\s*학과|학과|계열\s*(?:학부|학과|스쿨)|학부))"
        r"(?:\s*전체)?\s+(?P<years>[1-8](?:\s*[~～-]\s*[1-8])?\s*학년\s*재학생)"
        r"(?P<reference>\(20\d{2}\s*(?:년|년도)\s*기준\))?",
        t,
    )
    if cohort and not _WIDENING.search(t):
        rows = [_unknown(cohort["major"]), condition_rule(cohort["years"])]
        if cohort["reference"]:
            rows.append(_unknown(cohort["reference"]))
        return conjunction(rows)
    # Preserve any extra qualification following the shared numeric limit.
    m = re.fullmatch(
        r"직전\s*학기\s*또는\s*(?:누적|총)\s*평점평균\s*([^※]+?)(?:\s*※\s*(성적이 없는 경우 추천 불가))?",
        t,
    )
    if m:
        clauses = [condition_rule(p + " 평점평균 " + m[1].strip()) for p in ("직전학기", "누적")]
        if all(_known(c) for c in clauses):
            grades = {"operator": "any", "conditions": clauses}
            return conjunction([grades, _unknown(m[2])]) if m[2] else grades
    # Never turn the failure of one alternative or a preference into a rejection.
    if re.search(r"우대|권고|우선|장려|미적용|예외", t):
        return _unknown(t)
    if match := _CREDIT_EXCLUSION.fullmatch(t):
        opposite = {"미만": "이상", "이하": "초과", "초과": "이하", "이상": "미만"}
        return condition_rule(f"{match[1]} {match[2]}학점 {opposite[match[3]]}")
    if match := re.fullmatch(
        r"(직전\s*학기|누적)에\s*(?:이수|취득)한\s*학점이\s*(\d{1,3}\s*학점\s*(?:미만|이하|이상|초과))인\s*(?:자|학생)",
        t,
    ):
        return condition_rule(f"{match[1]} {match[2]}")
    # An explicit grade-point heading labels the primary score. A second
    # quantity needs its own reference period; never borrow the first one's.
    academic = re.fullmatch(
        r"(?:평점|GPA)\s*기준\s*[:：]\s*(직전\s*학기|누적)\s*성적\s*"
        r"(\d(?:\.\d{1,2})?\s*\(\s*백분위\s*\d{1,3}\s*점\s*\)\s*(?:이상|초과|이하|미만))"
        r"(?:\s+및\s+((?:(?:직전\s*학기|누적)\s*)?(?:이수|취득)\s*학점\s*"
        r"\d{1,3}\s*학점\s*(?:이상|초과|이하|미만)))?",
        t,
    )
    if academic and (grade := _grade_with_equivalent(f"{academic[1]} 평점평균 {academic[2]}")):
        return conjunction([grade, condition_rule(academic[3])]) if academic[3] else grade
    if grade := _grade_with_equivalent(t):
        return grade
    # Only split an independently parseable first predicate from a separately
    # labelled grade. No units, periods, operators or exceptions cross the join.
    if pair := re.fullmatch(r"([^,，]+?)(?:이며\s*[,，]?|[,，])\s*(.+)", t):
        first = condition_rule(pair[1])
        second = _grade_with_equivalent(pair[2])
        if first.get("kind") in {"credits", "aid_bracket"} and second:
            return conjunction([first, second])
    result = condition_rule(t)
    if _known(result):
        return result
    # A clearly joined requirement may contain additional free-text restrictions.
    m = re.fullmatch(r"(?:정규학기\s+)?(학부\s+)?재학생으로서\s+(.+)", t)
    if m and not _WIDENING.search(t):
        return conjunction([condition_rule((m[1] or "") + "재학생"), _unknown(m[2])])
    return result if _typed(result) else _unknown(t)


def _surface(block):
    return block.value.lstrip("※ ").strip()


def _rows(doc):
    headings = [(i, m) for i, b in enumerate(doc.blocks) if (m := _HEADING.fullmatch(b.value))]
    if len(headings) != 1:
        return None
    start, label = headings[0]
    head = doc.blocks[start]
    end = next(
        (
            i
            for i in range(start + 1, len(doc.blocks))
            if _END.fullmatch(doc.blocks[i].value) and doc.blocks[i].depth <= head.depth
        ),
        None,
    )
    if end is None or not 1 < end - start <= 20:
        return None
    members = doc.blocks[start + 1 : end]
    # A separate quantifier or dangling connector can group several lines.
    if any(
        re.search(
            r"택\s*[일1]|(?:다음|아래|이들).*(?:하나|어느|선택)|중\s*(?:어느|하나|택)|(?:이거나|또는|혹은|그리고|및)\s*[:：]?$|^(?:또는|혹은)",
            _surface(b),
        )
        for b in members
    ):
        return None
    return head, members, doc.blocks[end], label


# Only a complete, known subject label may acquire the following bare value.
# A new bullet, footnote, table cell, or disjunct starts a new scope.
_WRAPPED_LABEL = re.compile(
    r"(?:\(?(?:직전\s*학기|누적)\s*(?:기준)?\)?\s*(?:이수\s*학점|취득\s*학점|평점평균|백분위\s*점수)|"
    r"(?:\(?20\d{2}\s*(?:학년도|년도|년|-)\s*[12]\s*학기\s*(?:기준)?\)?\s*)?"
    r"(?:한국장학재단\s*)?학자금\s*지원\s*구간)\s*[:：]?"
)


def _join_wrapped(doc, members):
    merged = {}
    omitted = set()
    for left, right in pairwise(members):
        if (
            left.id in omitted
            or left.table
            or right.table
            or left.kind not in {"paragraph", "item"}
        ):
            continue
        joined = left.value.rstrip(":： ") + " " + right.value
        alternate_note = (
            right.kind == "footnote"
            and not (left.review or right.review)
            and right.value.startswith("※")
            and (left_line := re.match(r"text line (\d+),", left.locator))
            and right.locator.startswith(f"text line {int(left_line[1]) + 1},")
            and (_aid_alternative(_surface(left), _surface(right)) is not None)
        )
        wrapped_value = (
            right.kind == "paragraph"
            and not left.review
            and not right.review
            and not right.marker
            and _WRAPPED_LABEL.fullmatch(_surface(left))
            and _known(_clause(joined))
        )
        if not alternate_note and not wrapped_value:
            continue
        both = replace(
            left,
            value=joined,
            text=left.text + "\n" + right.text,
            locator=left.locator + "; " + right.locator,
        )
        merged[left.id] = both
        omitted.add(right.id)
    if not merged:
        return doc, members
    return replace(
        doc, blocks=tuple(merged.get(b.id, b) for b in doc.blocks if b.id not in omitted)
    ), tuple(merged.get(b.id, b) for b in members if b.id not in omitted)


def _academic_alternatives(t):
    sentence, mark, note = t.partition("※")
    if mark and note.strip() != "성적이 없는 경우 추천 불가":
        return False
    clause = _clause(sentence.strip())
    if clause.get("operator") != "any":
        return False
    # An unlabelled academic average lacks a provable scoring scale. Its
    # spelling still corroborates a self-contained choice of academic scores.
    return all(
        child.get("kind") in {"percentile", "gpa", "score_100"}
        or child.get("kind") == "unparsed"
        and re.fullmatch(
            r"(?:직전|전(?:\(全\))?|전체|누적)\s*학기\s*(?:성적\s*)?평균\s*"
            r"\d{1,3}(?:\.\d+)?\s*점\s*(?:이상|이하|미만|초과)",
            child["value"],
        )
        for child in clause["conditions"]
    )


# An opaque sibling cannot be presumed independent simply because it lacks a
# familiar exception keyword. These forms name what they constrain positively.
_STUDY_TERM = r"20\d{2}\s*(?:학년도|년도|년|-)\s*[12]\s*학기"
# Bound the subject of ancillary predicates, without promoting them into a
# machine decision. The same single predicates can be reordered or combined.
_ACADEMIC_FACT = re.compile(
    rf"(?:(?:{_STUDY_TERM}|20\d{{2}}학년도)(?:에도|에)?\s*)?"
    r"(?:현재\s*)?(?:정규\s*학기\s*)?(?:학부\s*)?재학(?:생|\s*(?:필수|권고))|"
    r"(?:학교에서\s*)?\d+\s*(?:개\s*)?(?:이상|초과|이하)의\s*학기를\s*이수|"
    r"졸업까지\s*\d+\s*(?:개\s*)?(?:이상|초과|이하)의\s*학기가\s*"
    r"(?:남은|남아\s*있는)\s*(?:학생|자)|"
    r"(?:현재\s*)?졸업학기생\s*(?:신청|지원)\s*불가|"
    r"(?:장학금\s*)?수혜기간\(\d+(?:년|개월)\)\s*중\s*(?:계속\s*)?학업\s*(?:권고|필수)|"
    r"(?:어려운\s*가정환경에서도\s*)?학구열이\s*높고\s*성적이\s*우수한\s*(?:자|학생)"
)
_AWARD_PROHIBITION = re.compile(
    rf"(?:{_STUDY_TERM}\s*)?(?:현재\s*)?타\s*(?:생활비성\s*|등록금성\s*)?장학금을?\s*"
    r"수혜받지\s*않은\s*(?:자|학생)|(?:교외장학금\([가-힣 ,]+\),?\s*)?"
    r"(?:생활비성|등록금성)\s*(?:교내|교외)장학금\s*\d+만?원\s*(?:이상|초과)\s*수혜자\s*(?:추천|지원)\s*불가"
)


def explicit_document_requirement(text):
    return (
        re.fullmatch(
            r"(?:(?:지역\s*)?(?:단체장|학교장|기관장)의\s*)?"
            r"(?:활동\s*확인서|추천서|신청서)\s*(?:소지|제출)\s*필수",
            text,
        )
        is not None
    )


def _independent_member(t):
    if (
        _known(_clause(t))
        or _academic_alternatives(t)
        or _AWARD_PROHIBITION.fullmatch(t)
        or explicit_document_requirement(t)
    ):
        return True
    parts = re.split(
        rf"으로서\s+|하였으며,?\s+|\s+및\s+|,\s+|/|\s+(?={_STUDY_TERM})|\((?=현재\s*졸업학기생)", t
    )
    return all(_ACADEMIC_FACT.fullmatch(part.rstrip(")")) for part in parts)


def _necessary_scope(doc, head, blocks, explicit):
    if (
        not explicit
        or doc.issues
        or doc.attachments
        or re.search(r"정정|수정|변경|트랙|전형별|유형별", doc.title)
    ):
        return False
    previous = ""
    for block in doc.blocks:
        t = _surface(block)
        if (
            len(block.text) > 1200
            or block.table
            or block.review
            or "|" in t
            or re.search(
                r"정정|수정\s*(?:전|후|내용)|전형별|트랙|유형별|특별\s*전형|일반\s*전형|별도\s*전형|"
                r"선택\s*사항|택\s*[일1]|선택\s*(?:조건|요건)|선택\s*가능|지원\s*가능한\s*경우",
                t,
            )
        ):
            return False
        if _EXTERNAL.search(t):
            if (
                not _FORM_ONLY.fullmatch(t)
                or _QUALIFICATION_SUBJECT.search(t)
                or _WIDENING.search(t)
            ):
                return False
            previous = t
            continue
        if (
            block != head
            and block not in blocks
            and (block.kind == "footnote" or "※" in t or _QUALIFICATION_SUBJECT.search(t))
            and not (_DOCUMENT_NOTE.fullmatch(t) or _QUOTA_RANKING_NOTE.fullmatch(t))
        ):
            return False
        award_exception = (
            block in blocks
            and _AWARD_NOTE.fullmatch(t)
            and "장학금" in previous
            and re.search(r"수혜받지\s*않|수혜자\s*추천\s*불가", previous)
        )
        if block in blocks and not award_exception and not _independent_member(t):
            return False
        if _WIDENING.search(t) and not (
            award_exception
            or block in blocks
            and (_academic_alternatives(t) or _CREDIT_EXCLUSION.fullmatch(t))
        ):
            return False
        previous = t
    return all(
        (b.parent is None or b.parent == head.id) and b.kind in {"item", "paragraph", "footnote"}
        for b in blocks
    )


def _evidence(value, doc, block, method, status):
    return Evidence(
        value,
        doc.url,
        block.locator,
        method,
        status,
        quote=block.text,
        content_sha256=doc.content_sha256,
    )


def capture_section(record, doc):
    """Supplement an entirely opaque tree. Never close the publisher's full requirements."""
    if record.requirements_complete or not (section := _rows(doc)):
        return record
    fields = dict(record.evidence)
    old = fields.get("required_rule")
    if old and old.method == "detail-labelled-text":
        try:
            old_rule = validate_rule(json.loads(old.value))
        except (TypeError, ValueError, KeyError):
            return record
    else:
        old_rule = None
    coverage = fields.get("requirements_coverage")
    if coverage:
        # A failed outline can provide a bounded heading with zero executable
        # nodes. Keep that certificate and all its issues; only add partial
        # observations when no competing structure or program was detected.
        marker = structured_evidence({"value": coverage.value})
        if not (
            isinstance(marker, dict)
            and coverage.method == "document-requirement-coverage"
            and coverage.status == EvidenceStatus.VERIFIED
            and coverage.content_sha256 == doc.content_sha256
            and coverage.url == doc.url
            and marker.get("notice_id") == doc.notice_id
            and marker.get("node_count") == 0
            and marker.get("program") is None
            and marker.get("close") == "bounded_section"
            and marker.get("start") == section[0].locator
            and isinstance(marker.get("issues"), list)
            and all(isinstance(issue, str) for issue in marker["issues"])
            and "LIST_STRUCTURE_UNRESOLVED" in marker["issues"]
            and set(marker["issues"])
            <= {"LIST_STRUCTURE_UNRESOLVED", "EXCEPTION_UNRESOLVED", "SOURCE_INCOMPLETE"}
            and not any(k.startswith("requirement_node_") for k in fields)
        ):
            return record
    if old and (
        old.status == EvidenceStatus.CONFLICT
        or old.method != "detail-labelled-text"
        or old_rule is None
        or _typed(old_rule)
    ):
        return record
    header, blocks, end, label = section
    doc, blocks = _join_wrapped(doc, blocks)
    if any(
        len(b.text) > 500 or len(b.locator) > 160 or CONTACT.search(b.text)
        for b in (header, *blocks, end)
    ):
        return record
    # Attributed school rules describe one stage. An audience plus enumerated
    # requirements can also have footnotes or an unverified item count. Keep
    # these newly recognized forms partial, including every recorded predicate.
    explicit = bool(label["common"] or label["all"]) and not (
        label["own"] or label["audience"] or label["count"]
    )
    necessary = (
        coverage is None
        and not re.match(r"^\d", end.value)
        and _necessary_scope(doc, header, blocks, explicit)
    )
    rows = [(header, condition_rule(label["audience"]), False)] if label["audience"] else []
    for block in blocks:
        t = _surface(block)
        if re.fullmatch(r"\|\s*구분\s*\|\s*자격요건\s*\|", t) or re.fullmatch(
            r"[^|:※]{1,45}\s우대", t
        ):
            continue
        rule = _clause(t)
        # Bind a decidable claim only for a complete standalone numeric or
        # student predicate in a demonstrated mandatory section. Footnotes
        # never create a mandatory predicate; inference remains local.
        decisive = (
            necessary
            and block.kind in {"paragraph", "item"}
            and (
                _known(rule)
                and rule.get("kind")
                in {
                    "aid_bracket",
                    "credits",
                    "gpa",
                    "percentile",
                    "score_100",
                    "enrollment",
                    "education_level",
                    "year_in",
                }
            )
        )
        rows.append((block, rule, decisive))
    if not any(_typed(r) for _, r, _ in rows):
        return record
    nodes = []
    for _, rule, _ in rows:
        if rule not in nodes:
            nodes.append(rule)
    combined = conjunction(nodes)
    if label["audience"] and combined.get("operator") == "all":
        # An item can repeat the status already stated in the heading.
        combined = conjunction(list({json_text(r): r for r in combined["conditions"]}.values()))
    try:
        validate_rule(combined)
    except ValueError:
        return record
    if len(json_text(combined)) > 1000:
        return record
    if label["own"] and old:
        # The previous excerpt can include a differently attributed requirement.
        # Preserve it for review without mixing issuers into one executable rule.
        fields["qualification_context_excerpt"] = old
    fields["required_rule"] = _evidence(
        json_text(combined), doc, header, METHOD, EvidenceStatus.PARTIAL
    )
    # Evidence is rebuilt per official detail, not merged across observations.
    signed = []
    for i, (b, rule, decisive) in enumerate(rows):
        key = PREFIX + str(i)
        row = _evidence(
            json_text(rule),
            doc,
            b,
            METHOD,
            EvidenceStatus.VERIFIED if decisive else EvidenceStatus.PARTIAL,
        )
        fields[key] = row
        signed.append([key, row.value, row.locator, row.quote, row.status])
    value = json_text(
        [
            _SCOPE_VERSION,
            doc.notice_id,
            digest(json_text(signed)),
            digest(json_text(combined)),
            digest(json_text([header.locator, header.text, end.locator, end.text])),
        ]
    )
    fields[SCOPE] = _evidence(value, doc, end, METHOD, EvidenceStatus.PARTIAL)
    return replace(record, evidence=fields, requirements_complete=False)


def section_proof(opportunity):
    fields = opportunity["evidence"]
    primary = fields.get("required_rule", {})
    marker = fields.get(SCOPE, {})
    title = fields.get("title", {})
    url = opportunity.get("official_url")
    if not (
        url
        and title.get("url") == url
        and title.get("value") == opportunity.get("title")
        and title.get("method") == "listing-detail-title-match"
        and title.get("status") == EvidenceStatus.VERIFIED
        and re.fullmatch(r"[0-9a-f]{64}", title.get("content_sha256") or "")
        and primary.get("method") == METHOD
        and primary.get("status") == EvidenceStatus.PARTIAL
    ):
        return None
    names = [name for name in fields if name.startswith(PREFIX)]
    keys = [PREFIX + str(i) for i in range(len(names))]
    if not 1 <= len(keys) <= 20 or set(names) != set(keys):
        return None
    for row in [primary, marker, *(fields[k] for k in keys)]:
        if (
            row.get("method") != METHOD
            or not row.get("quote")
            or not row.get("locator")
            or row.get("url") != url
            or row.get("content_sha256") != title["content_sha256"]
            or row.get("status") not in {EvidenceStatus.PARTIAL, EvidenceStatus.VERIFIED}
            or row.get("review_reason")
        ):
            return None
    notice_id = digest(canonical_url(url))[:32]
    signed = [
        [
            key,
            fields[key]["value"],
            fields[key]["locator"],
            fields[key]["quote"],
            fields[key]["status"],
        ]
        for key in keys
    ]
    rule = structured_evidence(primary)
    expected = json_text(
        [
            _SCOPE_VERSION,
            notice_id,
            digest(json_text(signed)),
            digest(json_text(rule)),
            digest(
                json_text(
                    [primary["locator"], primary["quote"], marker["locator"], marker["quote"]]
                )
            ),
        ]
    )
    if marker.get("value") != expected or opportunity.get("id") != notice_id:
        return None
    return rule, {
        key: structured_evidence(fields[key])
        for key in keys
        if fields[key]["status"] == EvidenceStatus.VERIFIED
    }


def apply_section_verdict(opportunity, profile, coverage, verdict):
    if not (proof := section_proof(opportunity)):
        return
    rule, necessary = proof
    result, checks = evaluate_rule(rule, profile)
    verdict.update(
        rule=rule,
        checks=checks,
        rule_source_field="required_rule",
        confirmed_requirements=result,
        requirements_complete=False,
        unconfirmed_conditions=[r for r in checks if r["status"] == "unknown"],
    )
    # Review flags apply to the full tree. Only the named, independently bound
    # necessary clause may justify rejection; all positive decisions stay open.
    allowed = {"SOURCE_INCOMPLETE", "RULE_UNPARSED", "GPA_SCALE_UNSPECIFIED", "TERM_UNSPECIFIED"}
    reason_fields = set(coverage["reason_fields"].get("EXCEPTION_UNRESOLVED", []))
    marker = opportunity["evidence"].get("requirements_review_exception", {})
    if (
        reason_fields
        and reason_fields <= {"required_rule", "requirements_review_exception"}
        and any(
            name.startswith(PREFIX)
            and _AWARD_NOTE.fullmatch(row.get("quote", "").lstrip("※ ").strip())
            and row.get("url") == marker.get("url")
            and row.get("content_sha256") == marker.get("content_sha256")
            and row.get("locator", "").startswith(marker.get("locator", "") + ", block ")
            for name, row in opportunity["evidence"].items()
        )
    ):
        allowed.add("EXCEPTION_UNRESOLVED")
    if (
        set(coverage["reasons"]) - allowed
        or verdict["decision"] != "NEEDS_VERIFICATION"
        or not necessary
    ):
        return
    for key, condition in necessary.items():
        if evaluate_rule(condition, profile)[0] == "unmet":
            verdict.update(
                status="ineligible",
                decision="INELIGIBLE",
                rule_source_field=key,
                evidence=opportunity["evidence"][key],
            )
            return
