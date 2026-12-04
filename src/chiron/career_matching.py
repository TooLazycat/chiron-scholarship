"""Rank owner-confirmed career experiences for one job and allocate them to prompts."""

import re
from collections import Counter
from datetime import date

from .applications import _INSTRUCTION_WORDS, FIELD_LABELS, _allocate, _asked_fields, _instruction
from .core import Question, hangul_spacing_key
from .semantic_retrieval import score_titles

# Extra words in application forms express the task, not an applicant's expertise.
_GENERIC = frozenset(
    [
        "써",
        "관한",
        "위한",
        "관하여",
        "구체적으로",
        "설명해",
        "경험한",
        "경험을",
        "작성해",
        "서술해",
        "본인이",
        "직무",
        "업무",
        "지원자",
        "지원자의",
        "소개해",
        "본인의",
        "개인의",
        "프로젝트",
        "개인",
        "팀",
        "어떤",
        "있는",
        "가장",
        "최근",
        "사례를",
        "역량을",
        "관련된",
        "수행했던",
        "수행하면서",
        "맡았던",
        "당시",
        "귀하",
        "어떻게",
        "활용한",
        "보여주는",
        "직접",
        "대하여",
        "해주세요",
        "것인지",
        "하나",
        "해당",
        "쓰시오",
        "적어주세요",
        "주요",
        "바탕으로",
        "과정",
        "대해",
        "대한",
        "소개",
        "내용을",
        "최대",
        "최소",
        "공백",
        "포함",
        "제외",
        "이내",
        "이하",
        "이상",
        "글자",
        "바이트",
        "utf8",
        "byte",
        "bytes",
    ]
)
_WORD = re.compile(r"c\+\+|c#|[a-z][a-z0-9]*(?:[.+#-][a-z0-9]+)*|[가-힣]+", re.I)
_TAIL = re.compile(r"(?:에서의|에서는|에서|으로|에게|와의|과의|와|과|을|를|이|가|의|은|는|에)$")
_INSTRUCTION_END = (
    "해본",
    "했던",
    "주세요",
    "하시오",
    "하십시오",
    "하세요",
    "해보세요",
    "해주십시오",
    "했나요",
    "인가요",
)
_METHODS = ("evidence", "word_bm25", "korean_bm25", "context_embedding", "fusion")


def _tokens(value):
    return {token.casefold() for token in _WORD.findall(value)}


def _stem(word):
    stem = _TAIL.sub("", word)
    if len(stem) == 1 and len(word) > 1 and "가" <= stem <= "힣":
        return word
    if stem == word and word.endswith("로") and len(word) >= 3:
        return word[:-1]
    return stem


def _topics(value):
    topics = set()
    for word in _tokens(
        re.split(r"\s*(?:\(|\[)\s*(?:(?:공백|최대|최소|utf|\d))", value, flags=re.I)[0]
    ):
        stem = _stem(word)
        if (
            stem
            and stem not in _GENERIC
            and word not in _GENERIC
            and word not in _INSTRUCTION_WORDS
            and not _instruction(word)
            and not word.endswith(_INSTRUCTION_END)
        ):
            topics.add(stem)
    return topics


def _individual_text(exp):
    # A team's outcome and inferred skills cannot establish personal experience.
    strings = [
        exp.get(k, "") for k in ("title", "role", "project", "task", "action", "individual_result")
    ]
    return " ".join([*strings, *exp.get("competencies", [])])


def _hits(topics, text, skills):
    words = _tokens(text)
    stems = {_stem(w) for w in words}
    # Korean action nouns often attach 하다 inflections in an evidence sentence.
    stems.update(
        re.sub(r"(?:(?:했|하였)(?:습니다|다|던|으며|고)|하(?:는|여|며|고|기|다)|한|해)$", "", w)
        for w in words
    )
    return {
        topic
        for topic in topics
        if topic in words
        or topic in stems
        or topic in skills
        or (
            len(topic) >= 2
            and all("가" <= c <= "힣" for c in topic)
            and any(
                w.startswith(topic)
                and w[len(topic) :] in {"한", "를", "을", "에서", "으로", "관리", "분석", "설계"}
                for w in words
            )
        )
    }


def _recent(exp):
    # Only explicit dates break ties. A recent database edit is not a recent experience.
    end = exp.get("end_date")
    if not end and (period := exp.get("period")):
        # A single date in free text could be the start; use only an explicit interval.
        endpoints = re.fullmatch(
            r"(\d{4}-\d{2}(?:-\d{2})?)\s*(?:~|～|–|부터)\s*(\d{4}-\d{2}(?:-\d{2})?)(?:까지)?",
            period.strip(),
        )
        if endpoints and endpoints[1] <= endpoints[2]:
            end = endpoints[2]
    if isinstance(end, str) and len(end) == 7:
        end += "-01"
    try:
        return date.fromisoformat(end).toordinal()
    except (TypeError, ValueError):
        return 0


def _rankings(job, experiences, prompt, method):
    if method not in _METHODS:
        raise ValueError(f"Unknown retrieval method: {method}")
    role = " ".join([job.get("role") or "", *job.get("competencies", []), *job.get("duties", [])])
    role_topics = _topics(role)
    topics = _topics(prompt)
    asked = _asked_fields(Question("question", prompt[:1000])) if prompt.strip() else ()
    # Preserve technology names containing punctuation and one-letter languages.
    docs = {key: _individual_text(exp) for key, exp in experiences.items()}
    query = " ".join(sorted(topics or role_topics))
    scores = score_titles(docs.items(), query)
    rankings = []
    for key, exp in experiences.items():
        skills = {hangul_spacing_key(c) for c in exp.get("competencies", [])}
        role_hits = _hits(role_topics, docs[key], skills)
        question_hits = _hits(topics, docs[key], skills)
        scope_hits = question_hits if topics else role_hits
        if method == "evidence":
            if not scope_hits:
                continue
            # A generic action in a record cannot substantiate an absent specialist
            # topic. Require every named topic in either order; inflected verbs
            # describing what to recount are ranking cues, not separate domains.
            stated_topics = {
                term
                for term in topics
                if not term.endswith(
                    ("한", "했던", "됐던", "했던지", "하고", "했던가", "만든", "하는")
                )
            }
            if stated_topics - question_hits:
                continue
            relevance = (
                len(question_hits),
                len(role_hits),
                len(skills & (topics or role_topics)),
                sum(bool(exp.get(k)) for k in asked),
            )
            quality = (
                bool(exp.get("evidence_ref")),
                bool(exp.get("role")),
                bool(exp.get("individual_result")),
                bool(re.search(r"\d", exp.get("individual_result", ""))),
                _recent(exp),
            )
            retrieval_tier = int(scores[key]["fusion"] * 5)
            score = (*relevance, retrieval_tier, *quality)
        else:
            score = scores[key][method]
            if score <= 0:
                continue
        rankings.append((score, key))
    return sorted(
        rankings,
        key=lambda pair: (
            tuple(-v for v in pair[0]) if isinstance(pair[0], tuple) else -pair[0],
            pair[1],
        ),
    )


def _eligible(experiences):
    return {
        exp["id"]: exp
        for exp in experiences
        if exp.get("status") == "user_confirmed" and exp.get("version") and not exp.get("conflict")
    }


def _selection(exp):
    if exp is None:
        return {"experience_id": None, "source_version": None, "fact_ids": []}
    if "fact_ids" in exp:
        ids = exp["fact_ids"]
        ids = list(ids.values()) if isinstance(ids, dict) else list(ids)
    else:
        ids = [f"{exp['id']}@{exp['version']}:{field}" for field in FIELD_LABELS if exp.get(field)]
    return {"experience_id": exp["id"], "source_version": exp["version"], "fact_ids": ids}


def rank_experiences(job, experiences, *, method="evidence"):
    """Return a role shortlist without fabricating an essay prompt."""
    eligible = _eligible(experiences)
    return [_selection(eligible[key]) for _, key in _rankings(job, eligible, "", method)]


def match_experiences(job, experiences, *, method="evidence"):
    """Assign each real prompt only its top evidence tier, retaining unresolved slots."""
    eligible = _eligible(experiences)
    rankings = {q["id"]: _rankings(job, eligible, q["prompt"], method) for q in job["questions"]}
    assigned = _allocate(rankings)
    counts = Counter(assigned.values())
    return [
        {
            "question_id": key,
            **_selection(eligible.get(assigned.get(key))),
            "reused": counts[assigned.get(key)] > 1,
        }
        for key in rankings
    ]
