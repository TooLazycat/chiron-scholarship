from collections.abc import Iterable
from datetime import UTC, date, datetime
from heapq import nsmallest
from itertools import islice

from .core import KST, EvidenceStatus, terms
from .eligibility import check_condition, evaluate_rule
from .financial_opportunities import funding_classification
from .notice_semantics import (
    application_tracks,
    condition_rule,
    conjunction,
    exclusion_rule,
    structured_evidence,
)

MATCH_FIELDS = ("eligibility", "required_conditions", "preferred_conditions", "organizer")


def _date_state(field, clock, *, start=False):
    if field.get("status") != EvidenceStatus.VERIFIED or not field.get("value"):
        return None
    if field["precision"] == "date":
        value = date.fromisoformat(field["value"])
        today = clock.astimezone(KST).date()
        if start:
            return "not_open_yet" if value > today else None
        if value == today:
            return "deadline_time_unknown"
        return "expired" if value < today else "upcoming"
    value = datetime.fromisoformat(field["value"])
    if start:
        return "not_open_yet" if value > clock else None
    return "expired" if value <= clock else "upcoming"


def _availability(fields: dict, clock: datetime) -> str:
    status = fields.get("opportunity_status", {})
    if status.get("status") == EvidenceStatus.VERIFIED and status.get("value") == "closed":
        return "closed"
    deadline = _date_state(fields.get("deadline_at", {}), clock)
    if deadline == "expired":
        return deadline
    if start := _date_state(fields.get("starts_at", {}), clock, start=True):
        return start
    mode = fields.get("deadline_mode", {})
    if mode.get("status") == EvidenceStatus.VERIFIED:
        if mode["value"] in {"until_filled", "first_come"}:
            return "capacity_unconfirmed"
        if mode["value"] == "rolling":
            return "rolling_unconfirmed"
    return deadline or "unknown"


def deadline_state(opportunity: dict, clock: datetime | None = None) -> str:
    return _availability(opportunity["evidence"], clock or datetime.now(UTC))


def _required(fields, profile, *, legacy=(), complete=False) -> dict:
    relevant = (
        "eligibility",
        "required_conditions",
        "required_rule",
        "excluded_conditions",
        "exception_conditions",
        "attachment_table_review",
        "detail_table_review",
    )
    conflict = any(
        fields.get(name, {}).get("status") == EvidenceStatus.CONFLICT for name in relevant
    )
    verified = fields.get("eligibility", {}).get("status") == EvidenceStatus.VERIFIED
    rule = structured_evidence(fields.get("required_rule", {}), verified=True)
    unresolved = [
        name
        for name in ("required_conditions", "excluded_conditions", "required_rule")
        if fields.get(name, {}).get("value")
        and (fields[name].get("status") != EvidenceStatus.VERIFIED or rule is None)
    ]
    if rule is not None:
        result, checks = evaluate_rule(rule, profile)
    elif verified and not legacy:
        result, checks = evaluate_rule(condition_rule(fields["eligibility"]["value"]), profile)
    else:
        checks = [{**item, "status": check_condition(item, profile)} for item in legacy if verified]
        states = {item["status"] for item in checks}
        result = "unmet" if "unmet" in states else "met" if states == {"met"} else "unknown"
    table_review = fields.get("attachment_table_review")
    detail_table_review = fields.get("detail_table_review")
    if (
        conflict
        or table_review
        or detail_table_review
        or unresolved
        or fields.get("exception_conditions", {}).get("value")
    ):
        verdict = "needs_review"
    elif result == "unmet" and verified:
        verdict = "ineligible"
    elif (
        not complete
        or not verified
        or result == "unknown"
        or any(item["kind"] == "unparsed" for item in checks)
    ):
        verdict = "needs_review"
    else:
        verdict = "eligible"
    return {
        "status": verdict,
        "decision": "CONFLICTING_EVIDENCE"
        if conflict
        else {
            "ineligible": "INELIGIBLE",
            "eligible": "ELIGIBLE",
            "needs_review": "NEEDS_VERIFICATION",
        }[verdict],
        "checks": checks,
        "evidence": fields.get("eligibility"),
        "rule": rule,
        "confirmed_requirements": result,
        "requirements_complete": bool(complete),
        "unconfirmed_conditions": [row for row in checks if row["status"] == "unknown"],
        "exceptions": fields.get("exception_conditions"),
        "attachment_review": table_review,
        "detail_table_review": detail_table_review,
        "unresolved_evidence_fields": unresolved,
        "preferred_conditions": fields.get("preferred_conditions"),
    }


def eligibility(opportunity: dict, profile: dict) -> dict:
    fields = opportunity["evidence"]
    complete = opportunity["requirements_complete"]
    if opportunity.get("notice_analysis", {}).get("reviewed_at"):
        original = fields.get("eligibility") or {}
        reviewed = fields.get("required_rule") or {}
        if (
            not original.get("value")
            and original.get("status") != EvidenceStatus.CONFLICT
            and reviewed.get("method") == "reviewed-public-clause"
            and reviewed.get("status") == EvidenceStatus.VERIFIED
            and reviewed.get("quote")
        ):
            fields = fields | {"eligibility": reviewed}
            complete = False
    verdict = _required(fields, profile, legacy=opportunity["requirements"], complete=complete)
    scoped_exceptions = [
        track["label"]
        for track in opportunity.get("notice_analysis", {}).get("tracks", [])
        if track["fields"].get("exception_conditions")
    ]
    if scoped_exceptions:
        verdict["scope_review"] = scoped_exceptions
        if verdict["decision"] in {"ELIGIBLE", "INELIGIBLE"}:
            verdict.update(status="needs_review", decision="NEEDS_VERIFICATION")
    return verdict


def _track_verdicts(opportunity: dict, profile: dict, clock: datetime) -> list[dict]:
    results = []
    for track in application_tracks(opportunity["evidence"]):
        fields = track["fields"]
        predicates = [
            condition_rule(item["value"])
            for field in ("eligibility", "required_conditions")
            if (item := fields.get(field)) and item.get("status") == EvidenceStatus.VERIFIED
        ]
        exclusion = fields.get("excluded_conditions", {})
        if exclusion.get("status") == EvidenceStatus.VERIFIED:
            predicates.append(exclusion_rule(exclusion["value"]))
        rule = conjunction(predicates) if predicates else None
        verdict, checks = evaluate_rule(rule, profile) if rule else ("unknown", [])
        if (
            fields.get("attachment_table_review")
            or fields.get("detail_table_review")
            or fields.get("exception_conditions")
            or any(
                fields.get(name, {}).get("value")
                and fields[name].get("status") != EvidenceStatus.VERIFIED
                for name in ("eligibility", "required_conditions", "excluded_conditions")
            )
        ):
            verdict = "unknown"
        results.append(
            {
                "label": track["label"],
                "availability": _availability(fields, clock),
                "confirmed_requirements": verdict,
                "checks": checks,
            }
        )
    return results


def preference_matcher(profile: dict, experiences: list[dict]):
    """Compile the local user's terms once and keep them outside the public database."""
    strengths = terms(
        " ".join(
            [
                profile.get("major", ""),
                *profile.get("skills", []),
                *profile.get("certifications", []),
                *profile.get("competencies", []),
            ]
        )
    )
    interests = terms(" ".join(profile.get("interests", [])))
    goals = terms(" ".join(profile.get("career_goals", [])))
    preferred = set(profile.get("preferred_categories", []))
    confirmed = {
        exp["id"]: terms(
            " ".join(
                [
                    exp["title"],
                    exp.get("project", ""),
                    exp.get("role", ""),
                    exp["action"],
                    *exp["tags"],
                    *exp.get("competencies", []),
                ]
            )
        )
        for exp in experiences
        if exp["status"] == "user_confirmed"
    }
    practiced = strengths.union(*confirmed.values())

    def matches(title, categories, details=()):
        vocabulary = terms(" ".join([title, *categories, *details]))
        goal_terms = goals & vocabulary
        return {
            "matched_terms": sorted((strengths | interests | goals) & vocabulary),
            "matched_categories": sorted(preferred.intersection(categories)),
            "experience_ids": [key for key, keywords in confirmed.items() if keywords & vocabulary],
            "career_goal_terms": sorted(goal_terms),
            "growth_terms": sorted(goal_terms - practiced),
        }

    return matches


def relevance_components(reasons: dict) -> dict[str, int]:
    return {
        "matched_terms": 3 * len(reasons["matched_terms"]),
        "preferred_categories": 2 * len(reasons["matched_categories"]),
        "confirmed_experiences": len(reasons["experience_ids"]),
        "career_goals": len(reasons["career_goal_terms"]),
    }


def relevance_score(reasons: dict) -> int:
    return sum(relevance_components(reasons).values())


def _preparation(opportunity):
    field = opportunity["evidence"].get("documents") or {}
    evidence = field if field.get("status") == EvidenceStatus.VERIFIED else None
    count = sum(question["basis"] == "official" for question in opportunity["questions"])
    return {
        "status": "requirements_observed" if evidence or count else "unknown",
        "documents": evidence,
        "official_questions": count,
        "observed_tasks": count + bool(evidence),
    }


def recommend(
    opportunities: Iterable[dict],
    profile: dict,
    experiences: list[dict],
    *,
    clock: datetime | None = None,
    matches=None,
    limit: int | None = None,
    mode: str = "ranked",
) -> list[dict]:
    matches = matches or preference_matcher(profile, experiences)
    clock = clock or datetime.now(UTC)

    if mode not in {"ranked", "eligibility"}:
        raise ValueError("Unknown recommendation mode")

    def candidates():
        for opportunity in opportunities:
            availability = deadline_state(opportunity, clock)
            if availability in {"expired", "closed"}:
                continue
            verdict = eligibility(opportunity, profile)
            if verdict["status"] == "ineligible":
                continue
            fields = opportunity["evidence"]
            details = [
                value for field in MATCH_FIELDS if (value := fields.get(field, {}).get("value"))
            ]
            reasons = matches(opportunity["title"], opportunity["categories"], details)
            components = relevance_components(reasons)
            score = sum(components.values())
            if mode == "ranked" and not score:
                # Keep funding candidates visible even for a user with no matching interests.
                funding = funding_classification(opportunity)
                if funding["kind"] not in {"work", "grant", "scholarship"}:
                    continue
            yield {
                "opportunity": opportunity,
                "eligibility": verdict,
                "availability": availability,
                "tracks": _track_verdicts(opportunity, profile, clock),
                "preparation": _preparation(opportunity),
                "reasons": reasons,
                "relevance_score": score,
                "relevance_components": components,
                "included_by": (
                    "eligibility_review"
                    if mode == "eligibility"
                    else "relevance"
                    if score
                    else "financial_support"
                ),
            }

    def order(candidate):
        return (
            candidate["relevance_score"] == 0,
            candidate["eligibility"]["status"] != "eligible",
            candidate["eligibility"]["confirmed_requirements"] != "met",
            candidate["availability"] not in {"upcoming", "deadline_time_unknown"},
            -candidate["relevance_score"],
            candidate["preparation"]["observed_tasks"]
            if candidate["preparation"]["status"] != "unknown"
            else float("inf"),
            candidate["opportunity"]["id"],
        )

    if mode == "eligibility":
        # The store supplies stable ID order, so a cursor can traverse every eligible or
        # unresolved candidate without collecting entire opportunity records in memory.
        return list(islice(candidates(), limit))

    return (
        sorted(candidates(), key=order)
        if limit is None
        else nsmallest(limit, candidates(), key=order)
    )
