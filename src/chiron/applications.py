import re
from collections import Counter, deque
from dataclasses import asdict

from .core import ChironError, Question, cleaned, digest, hangul_spacing_key, json_text, terms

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


def _claim_issue(claim, experience):
    if experience is None:
        return "missing"
    if experience["status"] != "user_confirmed":
        return "unconfirmed"
    field = claim.get("field")
    if field not in FIELD_LABELS:
        return "fact_mismatch"
    # Pre-source_version drafts encode the same revision in fact_id.
    if claim.get("fact_id") != f"{experience['id']}@{experience['version']}:{field}":
        return "revision_changed"
    if not experience.get(field):
        return "fact_mismatch"
    expected = _claim(experience, field)
    if "source_version" not in claim:
        expected.pop("source_version")
    elif type(claim["source_version"]) is not int:
        return "fact_mismatch"
    return None if claim == expected else "fact_mismatch"


def validate_claims(claims: list, experiences: dict) -> bool:
    return all(
        _claim_issue(claim, experiences.get(claim.get("experience_id"))) is None for claim in claims
    )


def reviewed_draft(draft, review_status, reviewed_at, experiences):
    affected = []
    for claim in draft["claims"]:
        experience = experiences.get(claim["experience_id"])
        reason = _claim_issue(claim, experience)
        if reason:
            affected.append(
                {
                    "fact_id": claim["fact_id"],
                    "reason": reason,
                    "current_version": experience["version"] if experience else None,
                }
            )
    evidence_status = "stale" if affected else "current" if draft["claims"] else "no_claims"
    return draft | {
        "evidence_review": {"status": evidence_status, "affected_claims": affected},
        "review_status": "needs_review"
        if review_status == "approved" and evidence_status != "current"
        else review_status,
        "recorded_review_status": review_status,
        "reviewed_at": reviewed_at,
    }


def _measure(text: str, unit: str | None) -> int | None:
    if unit == "characters":
        return len(text)
    if unit == "no_spaces":
        return sum(not ch.isspace() for ch in text)
    if unit == "utf8_bytes":
        return len(text.encode("utf-8"))
    return None


def _skill_key(value):
    return hangul_spacing_key(" ".join(value.strip().split()))


def competency_index(links):
    """Group confirmed skills by experience, retaining links to scoped and versioned facts."""
    groups = {}
    for link in links:
        facts = link["facts"]
        skill = facts.get("competencies")
        if not skill:
            continue
        unique = {_skill_key(value): value for value in skill["value"]}
        for key, label in unique.items():
            group = groups.setdefault(key, {"competency": label, "examples": []})
            group["examples"].append(
                {
                    "experience_id": link["experience_id"],
                    "source_version": link["source_version"],
                    "competency_fact_id": skill["fact_id"],
                    "document_quote_available": "source_span" in skill,
                    "related_facts": {
                        field: facts[field]["fact_id"]
                        for field in (
                            "project",
                            "role",
                            "action",
                            "individual_result",
                            "team_result",
                        )
                        if field in facts
                    },
                }
            )
    return [groups[key] for key in sorted(groups)]


_SKILL_PARTICLE = re.compile(r"(?:에서|으로|에게|로|과|와|을|를|이|가|의|은|는|에)$")
_SKILL_TOKEN = re.compile(r"[\w+#.\-]+")
_PROMPT_END = ("해주십시오", "하십시오", "해주세요", "해보세요")


def _skill_mentions(prompt, confirmed):
    # Match whole tokens (C++ and C# stay distinct), including Korean compounds
    # written with different spacing. Only observed, owner-confirmed labels qualify.
    labels = {_skill_key(c) for exp in confirmed.values() for c in exp.get("competencies", ())}
    hits, matched_words = set(), set()
    if not labels:
        return hits, matched_words
    longest = max(map(len, labels))
    words = list(_SKILL_TOKEN.finditer(prompt))
    for start in range(len(words)):
        for end in range(start, len(words)):
            if end > start and prompt[words[end - 1].end() : words[end].start()].strip():
                break
            phrase = prompt[words[start].start() : words[end].end()].rstrip(".")
            key = _skill_key(phrase)
            if len(key) > longest + 2:
                break
            for value in (key, _SKILL_PARTICLE.sub("", key)):
                if value in labels:
                    hits.add(value)
                    matched_words.update(terms(phrase))
    return hits, matched_words


def _literal_skills(text):
    # The general word tokenizer drops one-letter languages and their punctuation.
    literals = set()
    for token in _SKILL_TOKEN.findall(text):
        key = _SKILL_PARTICLE.sub("", token.rstrip(".").casefold())
        if re.fullmatch(r"[a-z](?:[+#]+)?", key):
            literals.add(key)
    return literals


def _instruction(word):
    stem = _PARTICLE.sub("", word)
    return (
        stem in _INSTRUCTION_WORDS
        or any(stem in cues for cues in _QUESTION_FIELDS.values())
        or word.endswith(_PROMPT_END)
    )


def _prompt_terms(words):
    # Preserve the exact project name as well as the instrumental form.
    return _search_terms(words) | {
        word[:-1] for word in words if word.endswith("로") and len(word) >= 3
    }


_TOPIC_SCOPE = re.compile(
    r"^\s*([가-힣]{2,}?)(?:에서(?:의)?\s+|에\s+(?:관한|대한)\s+|(?:와|과)\s+관련(?:된|한)\s+)"
)
_GENERAL_CONTEXT = {
    "당시",
    "여기",
    "저기",
    "그곳",
    "현장",
    "조직",
    "팀",
    "단체",
    "회사",
    "직장",
    "직무",
    "업무",
    "과정",
    "상황",
}


def _explicit_topic(prompt):
    # Only a leading, explicitly scoped noun is a mandatory match. A grammatical
    # instruction or abstract setting can be absent from any valid role description.
    match = _TOPIC_SCOPE.match(prompt)
    if match and not _instruction(topic := match[1]) and topic not in _GENERAL_CONTEXT:
        return topic
    return None


def _rank(opportunity, question, confirmed):
    exact_question_terms = terms(question.prompt) if question else set()
    question_terms = _prompt_terms(exact_question_terms)
    title_terms = _search_terms(terms(opportunity["title"]))
    asked = _asked_fields(question)
    skill_question = "competencies" in asked
    explicit_topic = _explicit_topic(question.prompt) if question and not skill_question else None
    named_skills, skill_words = (
        _skill_mentions(question.prompt, confirmed) if skill_question else (set(), set())
    )
    # Already matched competencies have equal weight regardless of their Korean spacing.
    topics = _prompt_terms(
        {word for word in exact_question_terms - skill_words if not _instruction(word)}
    )
    generic_question = bool(question) and not topics and not named_skills
    literal_skills = _literal_skills(question.prompt) if skill_question else set()
    if literal_skills:
        generic_question = False
    ranked = []
    for key, experience in confirmed.items():
        personal = [
            experience.get(field, "")
            for field in ("title", "project", "role", "task", "action", "individual_result")
        ]
        confirmed_skills = experience.get("competencies", [])
        own_text = " ".join([*personal, *confirmed_skills])
        literal_hits = len(literal_skills & _literal_skills(own_text)) if literal_skills else 0
        if literal_skills and not literal_hits:
            continue
        own_words = terms(own_text)
        exact_words = own_words | terms(
            " ".join(
                [
                    experience.get("context", ""),
                    experience.get("team_result", ""),
                    *experience["tags"],
                ]
            )
        )
        words = _search_terms(exact_words)
        direct_skills = len(named_skills & {_skill_key(c) for c in confirmed_skills})
        if explicit_topic and explicit_topic not in words:
            continue
        prompt_score = len(question_terms & words)
        exact_hits = len(exact_question_terms & exact_words)
        if skill_question:
            # A skill named only in a team's outcome or a tag is not an individual's example.
            own_terms = _search_terms(own_words)
            prompt_score = len(topics & own_terms) + literal_hits
            exact_hits = len(topics & own_words)
        title_score = len(title_terms & words)
        field_score = sum(bool(experience.get(field)) for field in asked)
        if (
            direct_skills
            or prompt_score
            or (generic_question and (title_score or field_score))
            or (not question and title_score)
        ):
            ranked.append(
                ((direct_skills, prompt_score, exact_hits, field_score, title_score), key)
            )
    return sorted(ranked, reverse=True)


def _allocate(rankings):
    # An augmenting path reassigns earlier choices only within each question's best
    # evidence tier. Maximum matching avoids unnecessary repeats without lowering fit.
    best = {
        key: [exp for score, exp in rows if score == rows[0][0]]
        for key, rows in rankings.items()
        if rows
    }
    assignment, holder = {}, {}
    for key in best:
        pending = deque([key])
        via = {key: None}
        free = None
        while pending and free is None:
            question = pending.popleft()
            for exp in best[question]:
                other = holder.get(exp)
                if other is None:
                    free = exp
                    break
                if other not in via:
                    via[other] = question
                    pending.append(other)
        if free is not None:
            while question is not None:
                previous = assignment.get(question)
                assignment[question] = free
                holder[free] = question
                free, question = previous, via[question]
    counts = Counter(assignment.values())
    for key, choices in best.items():
        if key not in assignment:
            selected = min(choices, key=lambda exp: counts[exp])
            assignment[key] = selected
            counts[selected] += 1
    return assignment


def _select(opportunity, question, experiences, experience_ids, limit):
    confirmed = {e["id"]: e for e in experiences if e["status"] == "user_confirmed"}
    if experience_ids is not None:
        if not isinstance(experience_ids, list) or len(experience_ids) > 5:
            raise ValueError("Choose at most five experiences")
        selected = []
        for key in dict.fromkeys(experience_ids):
            if key not in confirmed:
                raise ChironError("NOT_FOUND", "A selected confirmed experience was not found")
            selected.append(confirmed[key])
        return selected, []
    saved = opportunity.get("questions", [])
    plan = []
    if len(saved) > 1 and (question is None or asdict(question) in saved):
        rankings = {q["id"]: _rank(opportunity, Question(**q), confirmed) for q in saved}
        assigned = _allocate(rankings)
        counts = Counter(assigned.values())
        for item in saved:
            key = assigned.get(item["id"])
            plan.append(
                {
                    "question_id": item["id"],
                    "experience_id": key,
                    "source_version": confirmed[key]["version"] if key else None,
                    "reused": counts[key] > 1,
                }
            )
        if question:
            candidates = [key for score, key in rankings[question.id]]
            preferred = assigned.get(question.id)
            if preferred:
                candidates.remove(preferred)
                candidates.insert(0, preferred)
            return [confirmed[key] for key in candidates[:limit]], plan
    return [confirmed[key] for _, key in _rank(opportunity, question, confirmed)[:limit]], plan


def writing_context(opportunity, question, experiences, experience_ids=None) -> dict:
    relevant, plan = _select(opportunity, question, experiences, experience_ids, 5)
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
        "question_plan": plan,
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
    selected, _ = _select(opportunity, question, experiences, experience_ids, 1)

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
