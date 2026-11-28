from dataclasses import asdict

from .core import ChironError, Question, digest, json_text, terms

FIELD_LABELS = {
    "context": "당시 상황은 다음과 같습니다.",
    "task": "제가 맡은 과제는 다음과 같습니다.",
    "action": "제가 한 일은 다음과 같습니다.",
    "individual_result": "개인 성과는 다음과 같습니다.",
    "team_result": "팀 전체 성과는 다음과 같습니다.",
}


def _claim(experience: dict, field: str) -> dict:
    value = experience[field]
    return {
        "fact_id": f"{experience['id']}@{experience['version']}:{field}",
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
            or claim != _claim(experience, field)
        ):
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


def draft(
    opportunity: dict,
    question: Question,
    experiences: list[dict],
    experience_ids: list[str] | None = None,
) -> dict:
    if experience_ids is not None and (
        not isinstance(experience_ids, list) or len(experience_ids) > 5
    ):
        raise ValueError("Choose at most five experiences")
    keywords = terms(f"{question.prompt} {opportunity['title']}")
    confirmed = {e["id"]: e for e in experiences if e["status"] == "user_confirmed"}
    selected = []
    if experience_ids is not None:
        for key in dict.fromkeys(experience_ids):
            if key not in confirmed:
                raise ChironError("NOT_FOUND", "A selected confirmed experience was not found")
            selected.append(confirmed[key])
    else:
        ranked = sorted(
            (
                (len(keywords & terms(" ".join([e["title"], *e["tags"], e["action"]]))), e["id"])
                for e in confirmed.values()
            ),
            reverse=True,
        )
        selected = [confirmed[key] for score, key in ranked[:1] if score > 0]

    claims = []
    warnings = []
    omitted = False
    for experience in selected:
        for field in FIELD_LABELS:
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
    if not validate_claims(claims, confirmed):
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
