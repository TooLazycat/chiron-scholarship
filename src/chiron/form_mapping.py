"""Suggest owner-reviewable bindings for one discovered form without filling any control."""

import mimetypes
import re
import unicodedata
from collections import defaultdict

from .application_documents import _IDENTITY_POLICY, attachment_matches, document_kinds_in_label
from .application_form import _MAX_FILE

_ALIASES = {
    "name": (
        "이름",
        "성명",
        "지원자 이름",
        "지원자 성명",
        "지원자명",
        "full name",
        "applicant name",
        "name",
        "candidate name",
    ),
    "email": (
        "이메일",
        "전자우편",
        "이메일 주소",
        "지원자 이메일",
        "본인 이메일",
        "email",
        "email address",
        "applicant email",
        "candidate email",
    ),
    "phone": (
        "전화번호",
        "연락처",
        "휴대전화",
        "휴대전화 번호",
        "휴대폰 번호",
        "지원자 연락처",
        "본인 연락처",
        "휴대폰",
        "phone",
        "phone number",
        "mobile number",
        "applicant phone",
    ),
    "role": (
        "직무",
        "모집 직무",
        "지원 분야",
        "지원 직무",
        "모집 분야",
        "지원 포지션",
        "job role",
        "role",
        "position",
        "job title",
        "position applied for",
    ),
    "company": ("지원 기업", "지원 회사", "지원 기관", "모집 기업", "target company"),
}
_CONTACT = {"name", "email", "phone"}
_OTHER_PERSON = re.compile(
    r"비상|긴급|보호자|추천[인자]|담당자|지도교수|가족|대리인|상사|지인|동료|부모|배우자|고용주|제3자|"
    r"emergency|referee|reference|guardian|manager|supervisor|parent|recruiter",
    re.I,
)
_REQUIRED = re.compile(
    r"[\[(（]\s*(?:필수(?:\s*입력)?|선택(?:\s*입력)?|required|optional)\s*[\])）]|\*", re.I
)
_QUESTION = re.compile(
    r"^\s*(?:(?:자기소개서|자소서)\s*)?(?:문항|질문|question|q)\s*[.#]?\s*(\d{1,3})(?!\d)"
    r"\s*(?:번\s*)?[.):：-]?\s*",
    re.I,
)
_LIMIT_SUFFIX = re.compile(
    r"\s*[\[(（](?=[^\])）]*\d)(?=[^\])）]*(?:글?자|bytes?|바이트))"
    r"(?:[\d,\s자글바이트최대소공백포함제외이내상하미만~～-]|UTF|bytes?)+[\])）]\s*$",
    re.I,
)
_FORMAT_NAME = re.compile(
    r"(?<![a-z0-9])(?:pdf|docx?|hwpx?|pptx?|rtf|zip|odt|txt|jpe?g|png)(?![a-z0-9])", re.I
)
_EVIDENCE_FILE = re.compile(
    r"증명서|증빙|성적표|자격증|사본|지정\s*양식|transcript|certificate|proof", re.I
)


class _ReviewNeeded(Exception):
    pass


def _normal(text):
    text = unicodedata.normalize("NFKC", str(text)).casefold()
    return re.sub(r"[\W_]+", "", text)


_FIELD_NAMES = {_normal(alias): field for field, aliases in _ALIASES.items() for alias in aliases}


def _wording(text):
    # Keep meaningful punctuation such as C#, C++, slash and hyphen in role and prompt names.
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).rstrip(".?!")


def _semantic_field(field, label):
    # An explicit visible label takes precedence over an opaque internal input name.
    # Contradictory named controls are left to the owner.
    kind = _FIELD_NAMES.get(_normal(label))
    machine = {
        _FIELD_NAMES[_normal(value)]
        for value in (field["key"], field.get("id", ""))
        if _normal(value) in _FIELD_NAMES
    }
    if len(machine) > 1 or (kind and machine and kind not in machine):
        raise _ReviewNeeded("conflicting_field_labels")
    if label and not kind:
        return None
    return kind or next(iter(machine), None)


def _check_length(field, value):
    maximum = field.get("maxlength")
    if maximum is None:
        return
    if not re.fullmatch(r"\d{1,10}", str(maximum)) or len(value.encode("utf-16-le")) // 2 > int(
        maximum
    ):
        raise _ReviewNeeded("field_length_limit")


def _identity(field, semantic, job, facts):
    if _OTHER_PERSON.search(" ".join((field.get("label", ""), field["key"], field.get("id", "")))):
        raise _ReviewNeeded("other_person_or_context")
    hints = {"email": "email", "tel": "phone"}
    if (
        field["kind"] not in {"text", "email", "tel"}
        or hints.get(field["kind"], semantic) != semantic
    ):
        raise _ReviewNeeded("field_type_mismatch")
    if any(re.search(_IDENTITY_POLICY[semantic], rule) for rule in job.get("blind_rules", ())):
        raise _ReviewNeeded("blind_rule_review")
    candidates = [
        fact
        for fact in facts
        if fact.get("field") == semantic
        and fact.get("usable") is True
        and fact.get("status") == "user_confirmed"
        and fact.get("origin") != "inferred"
        and isinstance(fact.get("value"), str)
        and fact["value"].strip()
    ]
    if not candidates:
        raise _ReviewNeeded("no_confirmed_identity_fact")
    if len({fact["value"] for fact in candidates}) != 1:
        raise _ReviewNeeded("ambiguous_identity_fact")
    fact = min(candidates, key=lambda item: item["id"])
    _check_length(field, fact["value"])
    return {"fact": fact["id"]}


def _select(field, semantic, job):
    if semantic not in {"role", "company"} or not job.get(semantic):
        raise _ReviewNeeded("choice_requires_review")
    target = _wording(job[semantic])
    options = field.get("option_labels")
    if options is None:
        options = [{"value": value, "label": value} for value in field["options"]]
    matches = [
        choice["value"]
        for choice in options
        if choice["value"]
        and _wording(choice["label"]) == target
        and choice["value"] in field["options"]
    ]
    if len(matches) != 1 or field["options"].count(matches[0]) != 1:
        raise _ReviewNeeded("no_unique_matching_choice")
    return {"value": matches[0]}


def _question(field, label, job, packet):
    questions = {q["id"]: q["prompt"] for q in job.get("questions", ())}
    label = _LIMIT_SUFFIX.sub("", label).strip()
    number = _QUESTION.match(label)
    number_id = "q" + str(int(number[1])) if number else None
    body = label[number.end() :] if number else label
    prompt_ids = {
        qid
        for qid, prompt in questions.items()
        if body and _wording(_LIMIT_SUFFIX.sub("", prompt)) == _wording(body)
    }
    hints = {value for value in (field["key"], field.get("id")) if value in questions}
    if number_id:
        hints.add(number_id)
    if len(hints) > 1:
        raise _ReviewNeeded("conflicting_question_identifiers")
    if prompt_ids:
        hints = hints.intersection(prompt_ids) if hints else prompt_ids
    elif body and (_normal(body) not in {"답변", "답변입력", "응답", "answer", "response"}):
        raise _ReviewNeeded("unrecognized_question_prompt")
    if len(hints) != 1:
        raise _ReviewNeeded("ambiguous_or_unknown_question")
    qid = hints.pop()
    answer = packet.get("answers", {}).get(qid)
    if qid not in questions or not isinstance(answer, str) or not answer.strip():
        raise _ReviewNeeded("question_answer_unavailable")
    _check_length(field, answer)
    return {"question": qid}


def _attachment(field, label, job, packet):
    kinds = document_kinds_in_label(label)
    if len(kinds) != 1 or _EVIDENCE_FILE.search(label):
        raise _ReviewNeeded("ambiguous_or_external_attachment")
    kind = kinds[0]
    formats = {v.casefold() for v in _FORMAT_NAME.findall(label)}
    accepts = [item.strip().lower() for item in field.get("accept", "").split(",") if item.strip()]
    limit = field.get("max_bytes")
    if limit and not re.fullmatch(r"\d{1,10}", str(limit)):
        raise _ReviewNeeded("invalid_file_size_limit")
    options = []
    for row in packet.get("files", ()):
        fmt, size = row["format"], row["size_bytes"]
        if row["kind"] != kind or not attachment_matches(job, kind, fmt, size):
            continue
        mime = mimetypes.guess_type("document." + fmt)[0] or "application/octet-stream"
        if formats and fmt not in formats:
            continue
        if accepts and not any(
            item in {"." + fmt, mime} or item.endswith("/*") and mime.startswith(item[:-1])
            for item in accepts
        ):
            continue
        if size <= min(int(limit) if limit else _MAX_FILE, _MAX_FILE):
            options.append(fmt)
    if not options:
        raise _ReviewNeeded("no_compatible_generated_file")
    if len(options) != 1:
        raise _ReviewNeeded("attachment_format_requires_choice")
    return {"document": kind, "format": options[0]}


def _binding(field, job, packet, inventory):
    label = _REQUIRED.sub("", field.get("control_label", field.get("label", ""))).strip()
    kind = field["kind"]
    if kind == "file":
        return _attachment(field, label, job, packet)
    semantic = _semantic_field(field, label)
    if kind == "select":
        return _select(field, semantic, job)
    if semantic in _CONTACT:
        return _identity(field, semantic, job, inventory.get("facts", ()))
    if kind in {"text", "textarea"}:
        return _question(field, label, job, packet)
    raise _ReviewNeeded("unrecognized_field")


def suggest_mapping(schema, job, packet, inventory):
    """Propose typed bindings only; statuses and document verification remain the caller's gates."""
    mapping, unresolved, manual, inactive = {}, [], [], []
    duplicates = defaultdict(list)
    by_key = {field["key"]: field for field in schema["fields"]}
    for field in schema["fields"]:
        key, mode = field["key"], field["mode"]
        if mode == "manual":
            manual.append(key)
            continue
        if mode == "ignored":
            continue
        try:
            if schema["issues"]:
                raise _ReviewNeeded("schema_requires_review")
            if mode != "fill":
                raise _ReviewNeeded("unsupported_control")
            parent = field.get("when")
            if parent is not None:
                if parent not in mapping:
                    raise _ReviewNeeded("unresolved_parent_choice")
                if mapping[parent].get("value") != field["equals"]:
                    inactive.append(key)
                    continue
            proposal = _binding(field, job, packet, inventory)
            mapping[key] = proposal
            if "question" in proposal or "document" in proposal:
                duplicates[tuple(sorted(proposal.items()))].append(key)
        except _ReviewNeeded as error:
            unresolved.append({"key": key, "required": field["required"], "reason": str(error)})
    for keys in duplicates.values():
        if len(keys) > 1:
            for key in keys:
                del mapping[key]
                unresolved.append(
                    {"key": key, "required": by_key[key]["required"], "reason": "duplicate_binding"}
                )
    return {
        "schema_sha256": schema["schema_sha256"],
        "mapping": mapping,
        "unresolved": unresolved,
        "manual_fields": sorted(set(manual)),
        "inactive_fields": inactive,
        "issues": list(schema["issues"]),
    }
