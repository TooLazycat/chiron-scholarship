"""Validate structured client analyses against text explicitly supplied by the owner."""

import re
import unicodedata

from .core import cleaned, digest, json_text

DOCUMENT_KINDS = frozenset({"resume", "cover_letter", "portfolio", "credentials"})
_EXPERIENCE_FIELDS = {
    "title",
    "project",
    "role",
    "context",
    "task",
    "action",
    "individual_result",
    "team_result",
    "tags",
    "competencies",
}
_ENROLLMENT_LABELS = {
    "enrolled": ("재학생", "재학 중", "enrolled"),
    "leave": ("휴학생", "휴학 중", "leave of absence"),
    "graduated": ("졸업생", "graduated"),
}
_EDUCATION_LABELS = {
    "undergraduate": ("학부", "undergraduate"),
    "graduate": ("대학원", "graduate student"),
}
_OTHER_SUBJECT = re.compile(
    r"팀(?:이|은|의|\s+전체)|(?:팀원|동료|조원)(?:이|가|은|는|들이)|우리\s*조(?:가|는)|"
    r"\b(?:the team|our team|my colleague|my teammate)\b",
    re.I,
)
_SENTENCE_BREAK = re.compile(r"\n|(?<=[.!?。！？])[ \t]+")
_QUANTITY = re.compile(
    r"[+-]?\d+(?:[.,]\d+)*(?:[ \t]*(?:%p|%|퍼센트포인트|퍼센트|만원|억원|천원|원|학점|점|건|명|개|개월|년|배|시간|회))?",
    re.I,
)


def _normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _whole_quantities(text: str, start: int, end: int) -> bool:
    if not any(ch.isdigit() for ch in text[start:end]):
        return True
    return all(
        not (match.start() < start < match.end() or match.start() < end < match.end())
        for match in _QUANTITY.finditer(text)
    )


def _literal_in(value: str, quote: str) -> bool:
    text = _normalized(quote)
    return any(
        _whole_quantities(text, match.start(), match.end())
        for match in re.finditer(re.escape(_normalized(value)), text)
    )


def _sentence_context(source: str, start: int, end: int) -> str:
    left = 0
    right = len(source)
    for separator in _SENTENCE_BREAK.finditer(source):
        if separator.end() <= start:
            left = separator.end()
        elif separator.start() >= end:
            right = separator.start()
            break
    return source[left:right]


def _supported(field: str, value, quote: str) -> bool:
    if field == "year":
        return type(value) is int and bool(re.search(rf"(?<!\d){value}\s*학년", _normalized(quote)))
    if field in {"enrollment", "education_level"} and isinstance(value, str):
        labels = _ENROLLMENT_LABELS if field == "enrollment" else _EDUCATION_LABELS
        return any(_literal_in(label, quote) for label in labels.get(value, ()))
    values = value if isinstance(value, list) else [value]
    return 0 < len(values) <= 30 and all(
        isinstance(item, str) and item.strip() and _literal_in(item, quote) for item in values
    )


def _individual_statement(value: str, sentence: str) -> bool:
    if not isinstance(value, str) or _OTHER_SUBJECT.search(sentence):
        return False
    context = _normalized(sentence).rstrip(".!?。！？")
    claim = _normalized(value).rstrip(".!?。！？")
    # A clipped clause can lose negation, the actor or a later qualification.
    without_subject = re.sub(r"^(?:저는|제가|나는|내가)\s+", "", context)
    return claim in {context, without_subject}


def _held_credentials(values: list[str], context: str) -> bool:
    """Accept an explicit credential list or a simple first-person acquisition statement."""
    sentence = _normalized(context).strip().rstrip(".!?。！？")
    names = [_normalized(value) for value in values]
    if re.search(r"준비|예정|계획|미취득|미보유|만료|취소|불합격|pending|expired", sentence):
        return False
    header = re.fullmatch(
        r"(?:보유 자격증|자격증|보유 자격|certifications|credentials)\s*:\s*(.+)", sentence
    )
    if header:
        listed = [item.strip() for item in re.split(r"[,·;]", header[1])]
        return all(name in listed for name in names)
    if len(names) != 1:
        return False
    name = re.escape(names[0])
    return bool(
        re.fullmatch(
            rf"(?:(?:저는|제가|나는|내가)\s+)?{name}(?:\s*자격증)?(?:을|를)?\s*"
            r"(?:취득|획득|보유)(?:했습니다|하였습니다|했다|하고 있습니다|하고 있다|함)",
            sentence,
        )
        or re.fullmatch(rf"i (?:hold|earned|obtained) (?:the )?{name}(?: certification)?", sentence)
    )


def _checked_facts(facts: dict, source: str) -> tuple[dict, dict]:
    if not isinstance(facts, dict) or len(facts) > 20:
        raise ValueError("Expected at most 20 quoted facts")
    fields, evidence = {}, {}
    for field, fact in facts.items():
        if not isinstance(fact, dict) or fact.keys() != {"value", "quote"}:
            raise ValueError("Each fact needs a value and an exact quote")
        quote = cleaned(fact["quote"], 1600)
        offset = source.find(quote)
        end = offset + len(quote)
        if (
            offset < 0
            or not _whole_quantities(source, offset, end)
            or not _supported(field, fact["value"], quote)
        ):
            raise ValueError("A fact or its quote could not be traced to the supplied text")
        if field in {"action", "individual_result"} and (
            source.find(quote, offset + 1) >= 0
            or not _individual_statement(fact["value"], _sentence_context(source, offset, end))
        ):
            raise ValueError(
                "Individual attribution could not be traced to a unique source sentence"
            )
        if field == "certifications" and (
            not isinstance(fact["value"], list)
            or source.find(quote, offset + 1) >= 0
            or not _held_credentials(fact["value"], _sentence_context(source, offset, end))
        ):
            raise ValueError("Credential ownership and acquisition need explicit evidence")
        fields[field] = fact["value"]
        evidence[field] = {"quote": quote, "start": offset, "end": end}
    return fields, evidence


def document_fields(
    kind, title, source_text, profile, experiences, retain_source, *, validate_profile, validate_exp
) -> dict:
    if kind not in DOCUMENT_KINDS or type(retain_source) is not bool:
        raise ValueError("Unknown document kind or retention choice")
    source = cleaned(source_text, 64_000)
    profile_values, profile_evidence = _checked_facts({} if profile is None else profile, source)
    profile_values = validate_profile(profile_values)
    if experiences is None:
        experiences = []
    if not isinstance(experiences, list) or len(experiences) > 20:
        raise ValueError("Expected at most 20 experience analyses")
    entries = []
    for facts in experiences:
        if not isinstance(facts, dict) or facts.keys() - _EXPERIENCE_FIELDS:
            raise ValueError("Unsupported experience analysis fields")
        values, evidence = _checked_facts(facts, source)
        entries.append({"fields": validate_exp(values), "evidence": evidence})
    if not entries and not profile_values and not retain_source:
        raise ValueError("Supply quoted facts or opt in to keeping the source text")
    document = {
        "kind": kind,
        "title": cleaned(title, 200),
        "source_sha256": digest(source),
        "source_length": len(source),
        "profile": {"fields": profile_values, "evidence": profile_evidence},
        "experiences": entries,
        "status": "proposed",
    }
    if retain_source:
        document["source_text"] = source
    if len(json_text(document).encode()) > 320_000:
        raise ValueError("Structured document exceeds the storage limit")
    return document


def duplicate_candidates(candidate: dict, experiences: list[dict]) -> tuple[str | None, list[str]]:
    ignored = {"id", "version", "status", "evidence_ref", "inferred_competencies"}

    def comparable(fields):
        return {key: value for key, value in fields.items() if key not in ignored}

    title, action = _normalized(candidate["title"]), _normalized(candidate["action"])
    exact, possible = None, []
    for existing in experiences:
        if comparable(existing) == comparable(candidate):
            exact = existing["id"]
            break
        if title == _normalized(existing["title"]) or action == _normalized(existing["action"]):
            possible.append(existing["id"])
    return exact, possible
