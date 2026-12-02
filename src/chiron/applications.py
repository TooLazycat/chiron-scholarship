import re
from dataclasses import asdict

from .core import ChironError, Question, cleaned, digest, json_text, terms

FIELD_LABELS = {
    "context": "당시 상황은 다음과 같습니다.",
    "task": "제가 맡은 과제는 다음과 같습니다.",
    "action": "제가 한 일은 다음과 같습니다.",
    "individual_result": "개인 성과는 다음과 같습니다.",
    "team_result": "팀 전체 성과는 다음과 같습니다.",
    "project": "참여 프로젝트는 다음과 같습니다.",
    "role": "담당 역할은 다음과 같습니다.",
    "competencies": "확인한 역량은 다음과 같습니다.",
}
FIELD_OWNERSHIP = {
    "context": "context",
    "task": "individual",
    "action": "individual",
    "individual_result": "individual",
    "team_result": "team",
    "project": "context",
    "role": "individual",
    "competencies": "individual",
}
QUESTION_CUES = {
    "motivation": ("지원동기", "지원 동기", "지원 이유", "신청 사유"),
    "study_plan": ("학업계획", "학업 계획", "성장 계획", "계획"),
    "contribution": ("기여", "역할", "협업"),
    "challenge": ("문제", "해결", "어려움"),
    "results": ("성과", "결과", "배운"),
}
_DIGITS = re.compile(r"[+-]?\d+(?:[,.]\d+)*")
_NUMBERS = re.compile(r"[+-]?\d+(?:[,.]\d+)*(?:%p|%|\s*(?:건|명|개|원|개월|년|점|학점))?")


# Fields that can answer a generic question even when no project name is specified.
_QUESTION_FIELDS = {
    "role": ("역할", "담당", "협업", "기여", "팀워크", "협력"),
    "team_result": ("팀 성과", "팀의 성과", "팀 전체", "협업", "팀워크", "협력"),
    "individual_result": ("성과", "결과", "달성"),
    "competencies": ("역량", "기술", "스킬"),
    "task": ("문제", "어려움", "갈등", "과제"),
    "project": ("프로젝트",),
}
_PARTICLE = re.compile(r"(?<=[가-힣a-z0-9])(?:에서|으로|에게|과|와|을|를|이|가|의|은|는|에)$")
_INSTRUCTION_WORDS = {
    "본인",
    "본인의",
    "자신",
    "경험",
    "사례",
    "작성",
    "설명",
    "기술",
    "구체적",
    "맡은",
    "발휘한",
    "수행한",
    "관련",
    "답변",
    "소개",
    "지원",
    "동기",
    "사유",
    "이유",
    "학업",
    "계획",
    "활동",
    "주세요",
    "쓰세요",
    "설명하세요",
    "서술하세요",
    "소개하세요",
    "작성하세요",
}


def _search_terms(words):
    # Keep exact tokens too. A Korean syllable that looks like a particle may be part of a name.
    return words | {stem for word in words if len(stem := _PARTICLE.sub("", word)) >= 2}


def _asked_fields(question):
    prompt = question.prompt if question else ""
    # "기술하세요" asks the applicant to describe something; it does not request technical skills.
    prompt = re.sub(r"기술(?:하|해|할|한|합|했|해주|하여)\w*", "", prompt)
    return tuple(
        field for field, cues in _QUESTION_FIELDS.items() if any(cue in prompt for cue in cues)
    )


def experience_links(experiences):
    """Relationships within each confirmed experience revision, including its evidence pointer."""
    return [
        {
            "experience_id": exp["id"],
            "experience_title": exp["title"],
            "source_version": exp["version"],
            "evidence_ref": exp.get("evidence_ref"),
            "facts": {
                field: {
                    "fact_id": f"{exp['id']}@{exp['version']}:{field}",
                    "value": exp[field],
                    "ownership": FIELD_OWNERSHIP[field],
                }
                for field in FIELD_LABELS
                if exp.get(field)
            },
        }
        for exp in experiences
        if exp["status"] == "user_confirmed"
    ]


def _claim(experience: dict, field: str) -> dict:
    value = experience[field]
    if field == "competencies":
        value = ", ".join(value)
    return {
        "fact_id": f"{experience['id']}@{experience['version']}:{field}",
        "source_version": experience["version"],
        "experience_id": experience["id"],
        "experience_title": experience["title"],
        "field": field,
        "value": value,
        "sentence": f"{FIELD_LABELS[field]} {value}",
        "basis": "user_confirmed",
        "evidence_ref": experience.get("evidence_ref"),
    }


def validate_claims(claims: list, experiences: dict) -> bool:
    for claim in claims:
        experience = experiences.get(claim.get("experience_id"))
        field = claim.get("field")
        if (
            not experience
            or experience["status"] != "user_confirmed"
            or field not in FIELD_LABELS
            or not experience.get(field)
        ):
            return False
        expected = _claim(experience, field)
        if "source_version" not in claim:  # Older drafts already encode the revision in fact_id.
            expected.pop("source_version")
        elif type(claim["source_version"]) is not int:
            return False
        if claim != expected:
            return False
    return True


def _measure(text: str, unit: str | None) -> int | None:
    if unit == "characters":
        return len(text)
    if unit == "no_spaces":
        return sum(not ch.isspace() for ch in text)
    if unit == "utf8_bytes":
        return len(text.encode("utf-8"))
    return None


def _select(opportunity, question, experiences, experience_ids, limit):
    if experience_ids is not None and (
        not isinstance(experience_ids, list) or len(experience_ids) > 5
    ):
        raise ValueError("Choose at most five experiences")
    exact_question_terms = terms(question.prompt) if question else set()
    # Instrumental 로 commonly follows project names in questions. Preserve a stored
    # name's final 로 (광학회로 is a different project from 광학회).
    question_terms = _search_terms(exact_question_terms) | {
        word[:-1] for word in exact_question_terms if word.endswith("로") and len(word) >= 3
    }
    title_terms = _search_terms(terms(opportunity["title"]))
    asked = _asked_fields(question)
    generic_question = bool(question) and all(
        _PARTICLE.sub("", word) in _INSTRUCTION_WORDS
        or any(cue in word for cues in _QUESTION_FIELDS.values() for cue in cues)
        or word.endswith(("해주십시오", "하십시오", "해주세요", "해보세요"))
        for word in exact_question_terms
    )
    confirmed = {e["id"]: e for e in experiences if e["status"] == "user_confirmed"}
    selected = []
    if experience_ids is not None:
        for key in dict.fromkeys(experience_ids):
            if key not in confirmed:
                raise ChironError("NOT_FOUND", "A selected confirmed experience was not found")
            selected.append(confirmed[key])
    else:
        ranked = []
        for experience in confirmed.values():
            searchable = [experience.get("title", "")]
            searchable.extend(
                experience.get(key, "") for key in FIELD_LABELS if key != "competencies"
            )
            searchable.extend(experience["tags"])
            searchable.extend(experience.get("competencies", []))
            exact_words = terms(" ".join(searchable))
            words = _search_terms(exact_words)
            prompt_score = len(question_terms & words)
            title_score = len(title_terms & words)
            field_score = sum(bool(experience.get(field)) for field in asked)
            if (
                prompt_score
                or (generic_question and (title_score or field_score))
                or (not question and title_score)
            ):
                # Prefer an exact word when two projects differ only by a syllable
                # that could be a Korean particle (for example, 광학회 and 광학회로).
                exact_hits = len(exact_question_terms & exact_words)
                ranked.append(
                    (prompt_score, exact_hits, field_score, title_score, experience["id"])
                )
        ranked.sort(reverse=True)
        selected = [confirmed[row[-1]] for row in ranked[:limit]]
    return selected


def writing_context(opportunity, question, experiences, experience_ids=None) -> dict:
    relevant = _select(opportunity, question, experiences, experience_ids, 5)
    facts = [
        _claim(experience, field) | {"ownership": FIELD_OWNERSHIP[field]}
        for experience in relevant
        for field in FIELD_LABELS
        if experience.get(field)
    ]
    fields = opportunity["evidence"]
    return {
        "opportunity": {
            "id": opportunity["id"],
            "title": opportunity["title"],
            "url": opportunity["canonical_url"],
        },
        "question": asdict(question) if question else None,
        "question_focus": [
            name
            for name, phrases in QUESTION_CUES.items()
            if question and any(phrase in question.prompt for phrase in phrases)
        ],
        "facts": facts,
        "experience_links": experience_links(relevant),
        "documents": fields.get("documents"),
        "deadline": fields.get("deadline_at"),
        "official_questions": opportunity["questions"],
        "mode": "confirmed_facts_only",
    }


_SENTENCE_GAP = re.compile(r"(?<=[.!?。！？])[^\S\n]+")


def _review_spans(text, known, team_values, split_sentences):
    for line, paragraph in enumerate(text.splitlines(), 1):
        span = paragraph.strip()
        if not span:
            continue
        if not split_sentences or span in known or span in team_values:
            yield line, span, {}
            continue
        # A generated label and the following value comprise one attributed fact.
        start = 0
        indent = len(paragraph) - len(paragraph.lstrip())
        for gap in _SENTENCE_GAP.finditer(span):
            part = span[start : gap.start()]
            if part in FIELD_LABELS.values():
                continue
            yield line, part, {"column": indent + start + 1, "end_column": indent + gap.start() + 1}
            start = gap.end()
        location = (
            {"column": indent + start + 1, "end_column": indent + len(span) + 1} if start else {}
        )
        yield line, span[start:], location


def _edited_claims(text, facts, *, split_sentences=False):
    known = {}
    team_values = {}
    for claim in facts:
        known.setdefault(claim["sentence"], []).append(claim)
        if claim["field"] == "team_result":
            team_values.setdefault(claim["value"], []).append(claim)
        else:
            known.setdefault(claim["value"], []).append(claim)
    # Keep every nonnumeric character (including units and ownership labels) in the key.
    # A revision that changes only the digits can point to the exact source for review.
    numeric_sources = {}
    for sentence, candidates in known.items():
        if _DIGITS.search(sentence):
            template = _DIGITS.split(sentence)
            numeric_sources.setdefault(tuple(template), set()).update(
                c["fact_id"] for c in candidates
            )
    accepted, reviews, unknown_numbers = [], [], set()
    for line, span, location in _review_spans(text, known, team_values, split_sentences):
        candidates = known.get(span, [])
        team = team_values.get(span, [])
        if len(candidates) == 1 and not team:
            accepted.extend(candidates)
            claim = candidates[0]
            reviews.append(
                {
                    "line": line,
                    **location,
                    "status": "matched",
                    "fact_id": claim["fact_id"],
                    "source_version": claim.get("source_version"),
                    "field": claim["field"],
                }
            )
        else:
            if team and not candidates:
                reason = "team_attribution_required"
            elif candidates:
                reason = "ambiguous_fact"
            else:
                reason = "unverified_text"
                numbers = _NUMBERS.findall(span)
                unknown_numbers.update(number.strip() for number in numbers)
                if numbers:
                    template = tuple(_DIGITS.split(span))
                    related = sorted(numeric_sources.get(template, ()))
                    if related:
                        location = {**location, "conflicting_quantity_fact_ids": related}
            reviews.append(
                {
                    "line": line,
                    **location,
                    "status": reason,
                    "fact_id": None,
                    "source_version": None,
                }
            )
    return accepted, reviews, sorted(unknown_numbers)


def revised_draft(opportunity, question, experiences, text, *, revises=None) -> dict:
    text = cleaned(text, 10_000, required=False)
    facts = [
        _claim(experience, field)
        for experience in experiences
        if experience["status"] == "user_confirmed"
        for field in FIELD_LABELS
        if experience.get(field)
    ]
    claims, reviews, unknown_numbers = _edited_claims(text, facts, split_sentences=True)
    uncovered = [
        {"line": row["line"], "reason": row["status"]}
        for row in reviews
        if row["status"] != "matched"
    ]
    length = _measure(text, question.unit)
    warnings = []
    if question.limit is not None and (length is None or length > question.limit):
        warnings.append("Length limit is exceeded or its unit has not been confirmed.")
    if not claims or not any(claim["field"] == "action" for claim in claims):
        warnings.append("Include a confirmed individual action.")
    if len({claim["fact_id"] for claim in claims}) != len(claims):
        warnings.append("The same verified fact appears more than once.")
    state = "needs_review" if uncovered or unknown_numbers or warnings else "ready_for_review"
    result = {
        "question": asdict(question),
        "text": text,
        "claims": claims,
        "state": state,
        "length": length,
        "warnings": warnings,
        "uncovered_lines": uncovered,
        "claim_reviews": reviews,
        "unverified_numbers": unknown_numbers,
        "format": "verified_sentences",
    }
    if revises is not None:
        result["revises"] = revises
    return {"id": digest(json_text([opportunity["id"], result]))[:32], **result}


def verify_draft(draft_record: dict, experiences: dict) -> bool:
    claims = draft_record["claims"]
    if not validate_claims(claims, experiences):
        return False
    draft_format = draft_record.get("format")
    if draft_format in {"verified_lines", "verified_sentences"}:
        question = Question(**draft_record["question"])
        selected, reviews, _ = _edited_claims(
            draft_record["text"], claims, split_sentences=draft_format == "verified_sentences"
        )
        length = _measure(draft_record["text"], question.unit)
        return (
            draft_record["state"] == "ready_for_review"
            and bool(claims)
            and selected == claims
            and all(row["status"] == "matched" for row in reviews)
            and draft_record.get("claim_reviews", reviews) == reviews
            and len({claim["fact_id"] for claim in claims}) == len(claims)
            and any(claim["field"] == "action" for claim in claims)
            and (question.limit is None or (length is not None and length <= question.limit))
        )
    return draft_record["text"] == "\n".join(claim["sentence"] for claim in claims)


def draft(
    opportunity: dict,
    question: Question,
    experiences: list[dict],
    experience_ids: list[str] | None = None,
) -> dict:
    selected = _select(opportunity, question, experiences, experience_ids, 1)

    claims = []
    warnings = []
    omitted = False
    asked = _asked_fields(question)
    narrative = ("context", "task", "action", "individual_result", "team_result")
    # Reserve space for an attributable action before optional background. Without a limit,
    # keep the narrative order for general questions and foreground the fields explicitly asked for.
    required = ("action",) if question.limit is not None else ()
    priority = tuple(dict.fromkeys((*required, *asked, *narrative)))
    for experience in selected:
        for field in priority:
            if not experience.get(field):
                continue
            item = _claim(experience, field)
            text = "\n".join(row["sentence"] for row in [*claims, item])
            size = _measure(text, question.unit)
            if question.limit is not None and size is not None and size > question.limit:
                omitted = True
            else:
                claims.append(item)
    text = "\n".join(row["sentence"] for row in claims)
    intentional_action = any(claim["field"] == "action" for claim in claims)
    state = "ready_for_review" if intentional_action else "needs_review"
    if not intentional_action:
        warnings.append("Choose a relevant confirmed experience with space to include its action.")
    if question.limit is not None and question.unit is None:
        state = "needs_review"
        warnings.append("The official length unit needs confirmation.")
    if omitted:
        warnings.append("Some evidence was left out to stay within the length limit.")
    if not validate_claims(claims, {exp["id"]: exp for exp in selected}):
        raise ChironError("DRAFT_CONFLICT", "Draft claims lack confirmed evidence")
    result = {
        "question": asdict(question),
        "text": text,
        "claims": claims,
        "state": state,
        "length": _measure(text, question.unit),
        "warnings": warnings,
    }
    return {"id": digest(json_text([opportunity["id"], result]))[:32], **result}
