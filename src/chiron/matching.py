from datetime import UTC, date, datetime

from .core import KST, EvidenceStatus, terms


def deadline_state(opportunity: dict, clock: datetime | None = None) -> str:
    fields = opportunity["evidence"]
    status = fields.get("opportunity_status", {})
    if status.get("status") == EvidenceStatus.VERIFIED and status.get("value") == "closed":
        return "closed"
    deadline = fields.get("deadline_at", {})
    if deadline.get("status") != EvidenceStatus.VERIFIED:
        return "unknown"
    clock = clock or datetime.now(UTC)
    if deadline["precision"] == "date":
        end = date.fromisoformat(deadline["value"])
        today = clock.astimezone(KST).date()
        if end == today:
            return "deadline_time_unknown"
        return "expired" if end < today else "upcoming"
    end = datetime.fromisoformat(deadline["value"])
    return "expired" if end <= clock else "upcoming"


def eligibility(opportunity: dict, profile: dict) -> dict:
    checks = []
    profile_keys = {
        "enrollment": "enrollment",
        "graduation_by": "graduation_date",
        "skill": "skills",
        "institution": "institution_id",
    }
    verified = (
        opportunity["evidence"].get("eligibility", {}).get("status") == EvidenceStatus.VERIFIED
    )
    for requirement in opportunity["requirements"] if verified else []:
        expected = requirement["value"]
        value = profile.get(profile_keys[requirement["kind"]])
        if value is None:
            matched = None
        elif requirement["kind"] == "graduation_by":
            matched = date.fromisoformat(value) <= date.fromisoformat(expected)
        elif requirement["kind"] == "skill":
            matched = expected.casefold() in {skill.casefold() for skill in value}
        else:
            matched = value.casefold() == expected.casefold()
        state = "unknown" if matched is None else ("met" if matched else "unmet")
        checks.append({**requirement, "status": state})
    states = {check["status"] for check in checks}
    if "unmet" in states:
        verdict = "ineligible"
    elif not verified or not opportunity["requirements_complete"] or "unknown" in states:
        verdict = "needs_review"
    else:
        verdict = "eligible"
    return {
        "status": verdict,
        "checks": checks,
        "evidence": opportunity["evidence"].get("eligibility"),
    }


def preference_matcher(profile: dict, experiences: list[dict]):
    """Compile the local user's terms once, shared by shortlisting and explanations."""
    interests = terms(
        " ".join(
            [
                profile.get("major", ""),
                *profile.get("interests", []),
                *profile.get("skills", []),
            ]
        )
    )
    preferred = set(profile.get("preferred_categories", []))
    confirmed = {
        e["id"]: terms(" ".join([e["title"], *e["tags"]]))
        for e in experiences
        if e["status"] == "user_confirmed"
    }

    def matches(title, categories):
        vocabulary = terms(" ".join([title, *categories]))
        return {
            "matched_terms": sorted(interests & vocabulary),
            "matched_categories": sorted(preferred.intersection(categories)),
            "experience_ids": [key for key, keywords in confirmed.items() if keywords & vocabulary],
        }

    return matches


def relevance_score(reasons: dict) -> int:
    return (
        3 * len(reasons["matched_terms"])
        + 2 * len(reasons["matched_categories"])
        + len(reasons["experience_ids"])
    )


def recommend(
    opportunities: list[dict],
    profile: dict,
    experiences: list[dict],
    *,
    clock: datetime | None = None,
    matches=None,
) -> list[dict]:
    matches = matches or preference_matcher(profile, experiences)
    candidates = []
    for opportunity in opportunities:
        availability = deadline_state(opportunity, clock)
        if availability in {"expired", "closed"}:
            continue
        verdict = eligibility(opportunity, profile)
        if verdict["status"] == "ineligible":
            continue
        reasons = matches(opportunity["title"], opportunity["categories"])
        score = relevance_score(reasons)
        if not score:
            continue
        candidates.append(
            {
                "opportunity": opportunity,
                "eligibility": verdict,
                "availability": availability,
                "reasons": reasons,
                "relevance_score": score,
            }
        )
    return sorted(
        candidates,
        key=lambda c: (
            c["eligibility"]["status"] != "eligible",
            c["availability"] not in {"upcoming", "deadline_time_unknown"},
            -c["relevance_score"],
            c["opportunity"]["id"],
        ),
    )
