"""Read-only pointers to administrative conditions in a supplied local notice copy."""

import hashlib
import re
from pathlib import Path

from .collectors.eligibility_excerpts import CONTACT
from .collectors.extraction import _label
from .core import public_url

# These cues locate text for a reader. They never set applicant facts, create
# eligibility predicates, or change the application workflow.
_TOPICS = {
    "academic_score": (
        r"성적\s*(?:요건|기준|표|증명서)|평점|백분위|100\s*점\s*만점|이수\s*학점",
        "성적증명서의 학기와 점수 척도를 이 줄의 조건과 대조하세요.",
    ),
    "income_bracket": (
        r"학자금\s*지원\s*구간|소득\s*(?:구간|분위)",
        "지원구간 통지서에 적힌 학기와 구간을 확인하세요.",
    ),
    "program_application": (
        r"국가\s*근로\s*장학금\s*(?:미\s*)?(?:신청|선발|참여)",
        "해당 학기에 필요한 상태가 신청, 선발, 참여 중 무엇인지 확인하세요.",
    ),
    "affiliation": (
        r"[1-9]\s*학년\s*재학생|학과|전공|학적|정규\s*학기|휴학생",
        "해당 학과, 학년과 학적의 적용 범위를 원문에서 확인하세요.",
    ),
    "other_awards": (
        r"(?:다른|타|기존|교내|근로성)\s*(?:기관\s*)?(?:장학금|장학재단)|중복\s*수혜",
        "기존 지원금의 종류와 중복 수혜 예외를 확인하세요.",
    ),
    "document": (
        r"제출\s*서류|서류\s*(?:제출|누락)|[가-힣]{1,10}\s*(?:증명서|확인서|추천서|통지서)|강의\s*시간표|지원\s*신청서",
        "표시된 서류의 제출 대상, 시점과 원본 여부를 확인하세요.",
    ),
    "work_period": (
        r"근로\s*기간|근무\s*기간|근무\s*가능|근로\s*가능",
        "요구하는 기간과 본인이 근무 가능한 날짜를 대조하세요.",
    ),
    "attachment": (
        r"첨부\s*(?:파일|자료|문서)|붙임\s*(?:파일|자료|문서)",
        "공고에서 지정한 첨부 원문을 확인하세요.",
    ),
}
_TOPICS = {k: (re.compile(pattern), action) for k, (pattern, action) in _TOPICS.items()}
_QUALIFIERS = {
    "optional": r"생략\s*(?:가능|해도)|제출\s*(?:불필요|불요|필요\s*없|하지\s*않아도)|선택\s*(?:제출|사항)",
    "exception": r"예외|면제|미적용|적용(?:하지\s*않|\s*제외)",
    "exclusion": r"제외|지원\s*(?:불가|불허)|참여\s*불가|불인정|선발\s*불가",
    "preference": r"우대|우선\s*선발|동순위|동점자",
    "stage_limited": r"(?:선발|합격|통과)(?:된|한|자|자에\s*한해)(?:\s*(?:학생|지원자|대상자))?만|[12]\s*차\s*(?:합격|선발)자",
    "conditional": r"경우|해당\s*(?:자|시)|한해|단\s*[,，]|조건부|수\s*있음",
}
_QUALIFIERS = {k: re.compile(pattern) for k, pattern in _QUALIFIERS.items()}
_SCOPE_CHECKS = {
    "optional": "이 줄에서 생략하거나 선택할 수 있는 항목과 그 조건을 확인하세요.",
    "stage_limited": "어느 선발 단계의 지원자에게 적용되는지 확인하세요.",
    "exception": "어느 조건에 예외가 적용되며 어떤 자료로 확인하는지 대조하세요.",
    "exclusion": "제외되는 대상이나 서류, 함께 적힌 예외를 확인하세요.",
    "preference": "우선순위나 동점자 선정에만 적용되는지 확인하세요.",
    "conditional": "누구에게 어떤 경우에 적용되는지 원문의 단서를 확인하세요.",
}
_ROLE = {
    "eligibility": "eligibility",
    "required_conditions": "required",
    "excluded_conditions": "excluded",
    "preferred_conditions": "preferred",
    "exception_conditions": "exception",
    "documents": "documents",
}
_MAX_BYTES = 1_000_000
_MAX_OBSERVATIONS = 256


def _matches(pattern, text):
    return [{"start": m.start(), "end": m.end(), "text": m[0]} for m in pattern.finditer(text)]


def inspect_conditions(raw: bytes, *, source_url=None):
    """Locate exact source lines and local cues, without trusting a supplied URL."""
    if not isinstance(raw, bytes) or len(raw) > _MAX_BYTES:
        raise ValueError("Supply at most one megabyte of UTF-8 notice text")
    text = raw.decode("utf-8")
    source = {
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "url_as_supplied": public_url(source_url) if source_url else None,
    }
    observations = []
    omitted = {"contact": 0, "long_line": 0, "result_limit": 0}
    actions = set()
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        if len(line) > 3000:
            omitted["long_line"] += 1
            continue
        if CONTACT.search(line):
            omitted["contact"] += 1
            continue
        fields = {
            k: found for k, (pattern, _) in _TOPICS.items() if (found := _matches(pattern, line))
        }
        label, _ = _label(line.lstrip("\ufeff"))
        role = _ROLE.get(label)
        qualifiers = {
            k: found for k, pattern in _QUALIFIERS.items() if (found := _matches(pattern, line))
        }
        if not (fields or role or qualifiers):
            continue
        if len(observations) >= _MAX_OBSERVATIONS:
            omitted["result_limit"] += 1
            continue
        actions.update(fields)
        if not fields:
            actions.add("check_scope")
        observations.append(
            {
                "line": number,
                "quote": line,
                "topics": fields,
                "qualifiers": qualifiers,
                "explicit_field": role,
                "scope_checks": [_SCOPE_CHECKS[key] for key in qualifiers],
            }
        )
    guidance = {
        k: (
            _TOPICS[k][1] if k in _TOPICS else "이 줄이 적용되는 대상과 조건을 원문에서 확인하세요."
        )
        for k in sorted(actions)
    }
    return {
        "schema": "chiron.source-condition-inspection/1",
        "source": source,
        "coordinate_system": "1-based line; 0-based Unicode code-point spans [start,end) within the quoted line",
        "basis": "user_supplied_utf8_copy",
        "scope": "line_only",
        "observations": observations,
        "review_actions": guidance,
        "omitted": omitted,
        "requires_source_review": True,
    }


def inspect_condition_file(path: Path, *, source_url=None):
    with path.open("rb") as file:
        return inspect_conditions(file.read(_MAX_BYTES + 1), source_url=source_url)
