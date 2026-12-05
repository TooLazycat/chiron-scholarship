"""Ground explicit Korean job and form requirements in local source lines."""

import re
from collections import defaultdict
from decimal import Decimal

from .core import canonical_url, cleaned, digest, public_url
from .decision_trace import clarification_for_condition
from .eligibility import evaluate_rule
from .eligibility_context import SENSITIVE_FIELDS
from .matching import eligibility as opportunity_eligibility
from .notice_semantics import condition_rule, exclusion_rule

# Recognize complete labels only. A mention of a qualification in a preference,
# question, or third-party link must never become a mandatory condition.
_LABELS = {
    "company": ("기업명", "회사명", "기관명", "채용 기관", "채용 기업"),
    "role": ("모집 직무", "모집 분야", "지원 직무", "직무명", "채용 직무", "직무"),
    "duties": ("주요 업무", "담당 업무", "직무 내용", "업무 내용", "수행 업무"),
    "required": (
        "필수 지원 자격",
        "필수 자격",
        "지원 자격",
        "자격 요건",
        "필수 요건",
        "필수 조건",
        "지원 대상",
    ),
    "excluded": ("지원 제외 대상", "지원 제외", "결격 사유"),
    "preferred": ("우대 조건", "우대 자격", "우대 사항", "우대 요건"),
    "competencies": ("요구 역량", "직무 역량", "핵심 역량", "필요 역량"),
    "process": ("채용 절차", "전형 절차", "전형 과정", "전형 단계", "전형 안내"),
    "deadline": ("지원 마감", "접수 마감", "접수 마감일", "지원 마감일", "마감 일시", "마감"),
    "required_fields": ("필수 입력 항목", "필수 입력", "필수 항목"),
    "attachments": ("필수 제출 서류", "제출 서류", "첨부 파일", "필수 첨부"),
    "blind_rules": ("블라인드 채용 규칙", "블라인드 규정", "블라인드 규칙", "블라인드 채용"),
    "file_limits": ("파일 형식 및 용량 제한", "첨부 제한", "파일 제한", "파일 형식", "용량 제한"),
    "official_url": (
        "공식 지원 경로",
        "공식 지원 링크",
        "지원 URL",
        "지원 링크",
        "지원 주소",
        "접수 URL",
    ),
    "questions": ("자기소개서 문항", "서술형 문항", "자소서 문항", "자기소개서 질문", "문항"),
}
_BY_LABEL = {
    label.replace(" ", "").casefold(): key for key, names in _LABELS.items() for label in names
}
_SCALAR = ("company", "role", "deadline", "official_url")
_MARKER = re.compile(r"^(?:[-*•▪○■]\s*|\d+[.)]\s+)")
_QUESTION = re.compile(r"(?:(?:자기소개서|자소서|서술형|지원서)?\s*(?:문항|질문)|Q)\s*(\d+)", re.I)
_LIMIT = re.compile(
    r"(?P<mode>최소|최대)?\s*(?P<size>\d{1,3}(?:,\d{3})+|\d+)\s*"
    r"(?P<unit>글자|자(?![가-힣])|bytes?\b|바이트)(?:\s*(?P<bound>이내|이하|이상|미만|초과))?",
    re.I,
)
_FORMAT = re.compile(
    r"(?<![\w.])\.?(pdf|docx?|hwp[x]?|xlsx?|pptx?|png|jpe?g|zip|txt|md)(?![\w])", re.I
)
_SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(KiB|MiB|GiB|KB|MB|GB|bytes?|바이트)\b", re.I)


def _field(line):
    label, sep, value = (
        re.sub(r"^#{1,6}\s*", "", line.strip(), count=1).replace("：", ":", 1).partition(":")
    )
    label = label.strip(" \t[]*")
    if match := _QUESTION.fullmatch(label):
        return "questions", value.strip(), "q" + str(int(match[1]))
    key = _BY_LABEL.get("".join(label.split()).casefold())
    return key, value.strip() if sep else "", None


def _parse_lines(text, source):
    sections = []
    section = None
    waiting_for_value = False
    question_id = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        body = _MARKER.sub("", line)
        key, value, identifier = _field(body)
        if key:
            section, question_id = key, identifier
            waiting_for_value = not value
            if waiting_for_value:
                continue
        elif section and (
            waiting_for_value
            or line != body
            or raw != raw.lstrip()
            or section not in (*_SCALAR, "questions")
        ):
            # An unknown heading ends the previous section. It cannot inherit the
            # force of a mandatory requirement, nor hide a change in its scope.
            if re.match(r"^#{1,6}\s", body) or re.match(r"^[^:：]{1,55}[:：]", body):
                section = None
            value = body
        else:
            section, value = None, body
        waiting_for_value = False
        sections.append(
            {
                "field": section,
                "value": value,
                "source": source,
                "line": number,
                "quote": raw,
                "question_id": question_id,
            }
        )
        if section in _SCALAR:
            section = None
    return sections


def _question(text, identifier):
    caps = {}
    minima = {}
    issues = []
    for match in _LIMIT.finditer(text):
        unit = match["unit"].casefold()
        if unit in {"자", "글자"}:
            unit = "no_spaces" if "공백제외" in text.replace(" ", "") else "characters"
        else:
            unit = "utf8_bytes" if re.search(r"utf[ -]?8", text, re.I) else "bytes"
        amount = int(match["size"].replace(",", ""))
        if match["bound"] == "미만":
            amount -= 1
        if match["bound"] == "초과":
            amount += 1
        is_minimum = match["mode"] == "최소" or match["bound"] in ("이상", "초과")
        target = minima if is_minimum else caps
        if unit in target and target[unit] != amount:
            issues.append("conflicting_limits")
        target[unit] = amount
        if unit == "bytes":
            issues.append("unspecified_byte_encoding")
    if re.search(r"\d\s*[~～–-]\s*\d", text) or any(
        caps[u] < m for u, m in minima.items() if u in caps
    ):
        issues.append("review_length_range")
    if re.search(r"(?:각|한글|영문|영어)\s*\d+\s*(?:바이트|bytes?)", text, re.I):
        issues.append("review_custom_byte_counting")
    if len(text) > 1000:
        issues.append("review_long_question")
    if re.search(r"(?:자|글자|바이트|byte[s]?)\s*내외", text, re.I):
        issues.append("review_approximate_limit")
    unit = next(iter(caps), None)
    return {
        "id": identifier,
        "prompt": text,
        "limit": caps.get(unit),
        "unit": unit,
        "limits": caps,
        "minimums": minima,
        "review": sorted(set(issues)),
    }


def _attachment(row):
    text = row["value"]
    sizes = list(_SIZE.finditer(text))
    size = sizes[0] if len(sizes) == 1 else None
    formats = list(dict.fromkeys(m[1].lower() for m in _FORMAT.finditer(text)))
    unclear = bool(
        len(sizes) > 1
        or re.search(r"금지|불가|제외|최소|이상|초과|총합|합계|합산|전체\s*용량", text)
        or (row["field"] == "file_limits" and not size and not formats)
    )
    max_bytes = None
    # SI and IEC units stay distinct. A site that uses an undocumented binary
    # interpretation of MB may permit a larger file. Using SI is conservative.
    if size and not re.search(r"최소|이상|초과", text):
        unit = size[2].lower()
        power = "kmg".find(unit[0]) + 1
        max_bytes = int(Decimal(size[1]) * (1024 if "ib" in unit else 1000) ** power)
        if "미만" in text:
            max_bytes -= 1
    return {
        "text": text,
        "formats": formats,
        "needs_review": unclear,
        "max_bytes": max_bytes,
        "source": row["source"],
        "line": row["line"],
    }


def analyze_job(notice_text, *, source_url=None, form_text=""):
    """Analyze explicit statements only, preserving disagreements and unassigned lines.

    The caller identifies the provenance of the input. Parsing a URL here performs
    no request and cannot authenticate a site or authorize browser operation.
    """
    for value in (notice_text, form_text):
        cleaned(value, 1_000_000, required=False)
    if source_url is not None:
        source_url = public_url(source_url)
    rows = _parse_lines(notice_text, "notice") + _parse_lines(form_text, "form")
    seen = defaultdict(list)
    issues = []
    for row in rows:
        if row["field"] and row["value"] not in seen[row["field"]]:
            seen[row["field"]].append(row["value"])
    job = {key: seen[key] for key in _LABELS if key not in (*_SCALAR, "questions")}
    for key in _SCALAR:
        values = seen[key]
        job[key] = values[0] if len(values) == 1 else None
        if len(values) > 1:
            issues.append("conflicting_" + key)
    if job["official_url"]:
        try:
            job["official_url"] = public_url(job["official_url"], https_only=True)
        except ValueError:
            issues.append("invalid_application_url")
            job["official_url"] = None
    questions = {}
    question_rows = [row for row in rows if row["field"] == "questions"]
    reserved = {row["question_id"] for row in question_rows}
    ordinal = 1
    for row in question_rows:
        identifier = row["question_id"]
        if not identifier:
            while f"q{ordinal}" in questions or f"q{ordinal}" in reserved:
                ordinal += 1
            identifier = f"q{ordinal}"
        question = _question(row["value"], identifier)
        if identifier in questions and questions[identifier] != question:
            issues.append("conflicting_question_" + identifier)
        else:
            questions[identifier] = question
        issues.extend(identifier + "_" + cause for cause in question["review"])
    attachments = [
        _attachment(row) for row in rows if row["field"] in {"attachments", "file_limits"}
    ]
    if any(row["needs_review"] for row in attachments):
        issues.append("unresolved_attachment_rule")
    job.update(
        questions=list(questions.values()),
        attachment_rules=attachments,
        source_url=source_url,
        source_hashes={"notice": digest(notice_text), "form": digest(form_text)},
        evidence=[row for row in rows if row["field"]],
        unclassified=[row for row in rows if not row["field"]],
        review=sorted(set(issues)),
    )
    return job


def _text_eligibility(job, profile):
    """Use M08 on mandatory/exclusion clauses alone. Free-text coverage stays open."""
    checks = []
    states = []
    for field in ("required", "excluded"):
        for clause in job[field]:
            rule = (exclusion_rule if field == "excluded" else condition_rule)(clause)
            state, result = evaluate_rule(rule, profile)
            checks.append({"field": field, "clause": clause, "state": state, "checks": result})
            states.append(state)
    ambiguous = bool(
        job["unclassified"]
        or any(key in job["review"] for key in ("conflicting_company", "conflicting_role"))
    )
    # Unscoped text can contain an exception to an otherwise unmet requirement.
    status = "NEEDS_VERIFICATION"
    if not ambiguous:
        if "unmet" in states:
            status = "INELIGIBLE"
        elif job["required"] and states and all(state == "met" for state in states):
            status = "ELIGIBLE"
    questions = []
    if not ambiguous and not job["review"] and status == "NEEDS_VERIFICATION":
        for row in checks:
            for check in row["checks"]:
                if not check.get("may_resolve_decision"):
                    continue
                code, question = clarification_for_condition(check, profile)
                if code == "USER_FACT_MISSING" and question:
                    questions.append(
                        {
                            "field": check["kind"],
                            "question": question,
                            "clause": row["clause"],
                            "requires_consent": check["kind"] in SENSITIVE_FIELDS,
                        }
                    )
        questions.sort(key=lambda item: item["requires_consent"])
    return {
        "status": status,
        "checks": checks,
        "unresolved_source": ambiguous,
        "clarification": {"user_questions": questions[:1]},
    }


# Only fields with the same meaning in both contracts can be promoted. In
# particular, a notice's title or publisher does not identify an employer or role.
_STORED_FIELDS = {
    "employer_name": "company",
    "job_role": "role",
    "job_duties": "duties",
    "eligibility": "required",
    "required_conditions": "required",
    "excluded_conditions": "excluded",
    "preferred_conditions": "preferred",
    "selection": "process",
    "deadline_at": "deadline",
    "documents": "attachments",
    "application_url": "official_url",
}


def _stored_questions(job, item, issues, fixture):
    supplied = list(job["questions"])
    questions = {}
    pages = {canonical_url(url) for url in (item["official_url"], item["canonical_url"]) if url}
    authorized = set(pages)
    for key, field in item["evidence"].items():
        if (
            key.startswith("attachment_")
            and field.get("status") == "VERIFIED"
            and field.get("url")
            and canonical_url(field["url"]) in pages
            and str(field.get("value", "")).startswith("https://")
        ):
            try:
                authorized.add(canonical_url(field["value"]))
            except ValueError:
                continue
    for record in item["questions"]:
        basis = record["basis"]
        if not (
            (
                basis == "official"
                and record.get("url")
                and canonical_url(record["url"]) in authorized
            )
            or (basis == "fixture" and fixture)
        ):
            issues.add("unscoped_stored_question")
            continue
        qid = record["id"]
        question = _question(record["prompt"], qid)
        question.update(basis=basis, url=record.get("url"), data_origin=job["data_origin"])
        limit, unit = record.get("limit"), record.get("unit")
        if limit is not None:
            if not unit or (unit in question["limits"] and limit != question["limits"][unit]):
                issues.add("conflicting_question_limit_" + qid)
            else:
                question.update(limit=limit, unit=unit)
                question["limits"][unit] = limit
        issues.update(qid + "_" + code for code in question["review"])
        questions[qid] = question
    # Raw form ordinals and stored hash IDs are different namespaces. Exact
    # prompt agreement unifies them under the stored ID; changed wording needs review.
    stored = dict(questions)
    for parsed in supplied:
        if parsed["id"] in stored and stored[parsed["id"]]["prompt"] != parsed["prompt"]:
            issues.add("stored_form_questions_differ")
        matching = [q for q in stored.values() if q["prompt"] == parsed["prompt"]]
        if len(matching) == 1:
            if any(matching[0]["limits"].get(k) != v for k, v in parsed["limits"].items()):
                issues.add("conflicting_form_question_limit")
            continue
        if stored:
            issues.add("stored_form_questions_differ")
        questions.setdefault(parsed["id"], parsed)
    return list(questions.values())


def analyze_opportunity(item, notice_text="", *, source_url=None, form_text=""):
    """Combine an actual OpportunityStore.get() result with optional local form text."""
    job = analyze_job(
        notice_text, source_url=source_url or item.get("official_url"), form_text=form_text
    )
    issues = set(job["review"])
    job.update(
        opportunity_id=item["id"],
        data_origin=item["freshness"]["data_origin"],
        input_requirements={key: list(job[key]) for key in ("required", "excluded")},
    )
    fixture = item["modes"] == ["fixture"]
    if item["freshness"].get("legacy_fixture_conflict"):
        issues.add("stored_origin_requires_review")
    if item["evidence"].get("requirements_review_correction", {}).get("value"):
        issues.add("stored_correction_requires_review")
    for source_key, target in _STORED_FIELDS.items():
        fact = item["evidence"].get(source_key, {})
        value = fact.get("value")
        if fact.get("status") == "CONFLICT" or value and fact.get("status") != "VERIFIED":
            issues.add("unverified_stored_" + source_key)
            continue
        if not value:
            continue
        row = {
            "field": target,
            "stored_field": source_key,
            "source": "opportunity",
            "value": value,
            **{
                k: fact[k]
                for k in ("url", "quote", "locator", "method", "status", "content_sha256")
                if k in fact
            },
        }
        job["evidence"].append(row)
        if target == "official_url":
            try:
                value = public_url(value, https_only=True)
            except ValueError:
                issues.add("invalid_stored_application_url")
                continue
        if target in _SCALAR:
            if job[target] and job[target] != value:
                issues.add("conflicting_" + target)
                job[target] = None
            elif "conflicting_" + target not in issues:
                job[target] = value
        elif value not in job[target]:
            job[target].append(value)
        if target == "attachments":
            rule = _attachment(row | {"line": None})
            if rule["needs_review"]:
                issues.add("unresolved_attachment_rule")
            job["attachment_rules"].append(rule)
    for field in ("required", "excluded"):
        stored = {
            r["value"]
            for r in job["evidence"]
            if r["source"] == "opportunity" and r["field"] == field
        }
        job["input_requirements"][field] = [
            v for v in job["input_requirements"][field] if v not in stored
        ]
        if stored and job["input_requirements"][field]:
            issues.add("stored_" + field + "_differs")
    job["questions"] = _stored_questions(job, item, issues, fixture)
    job["review"] = sorted(issues)
    return job


def eligibility_for_job(job, profile, *, opportunity=None):
    """A linked notice retains native M08 completeness, exceptions and source checks."""
    if opportunity is None:
        if job.get("opportunity_id"):
            raise ValueError("Current stored opportunity is required")
        return _text_eligibility(job, profile)
    if job.get("opportunity_id") != opportunity["id"]:
        raise ValueError("Stored opportunity mismatch")
    native = opportunity_eligibility(opportunity, profile)
    additional = job["input_requirements"]
    external = _text_eligibility(job | additional, profile)
    status = native["decision"]
    if (
        external["unresolved_source"]
        or status == "CONFLICTING_EVIDENCE"
        or {
            "stored_required_differs",
            "stored_excluded_differs",
            "stored_origin_requires_review",
        }.intersection(job["review"])
    ):
        status = "NEEDS_VERIFICATION"
    elif (additional["required"] or additional["excluded"]) and status == "ELIGIBLE":
        status = external["status"]
    return {
        "status": status,
        "checks": native["checks"],
        "additional_checks": external["checks"],
        "unresolved_source": status == "NEEDS_VERIFICATION",
        "opportunity_decision": native["decision"],
        "requirements_complete": native["requirements_complete"],
        "clarification": native["clarification"],
    }
