import os
from collections.abc import Iterable
from datetime import UTC, date, datetime
from heapq import nsmallest
from itertools import islice

from .completeness import requirement_completeness
from .core import KST, EvidenceStatus, terms
from .decision_trace import explain_decision
from .eligibility import evaluate_rule
from .financial_opportunities import funding_classification
from .notice_semantics import (
    application_tracks,
    condition_rule,
    conjunction,
    exclusion_rule,
    review_application_dates,
    structured_evidence,
)
from .section_requirements import apply_section_verdict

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
    fields = review_application_dates(fields)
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
    evaluated_rule = rule
    if evaluated_rule is None and verified:
        evaluated_rule = (
            conjunction(list(legacy)) if legacy else condition_rule(fields["eligibility"]["value"])
        )
    result, checks = evaluate_rule(evaluated_rule, profile) if evaluated_rule else ("unknown", [])
    table_review = fields.get("attachment_table_review")
    detail_table_review = fields.get("detail_table_review")
    partial = None
    if RELAX_INELIGIBLE != "off":
        source = fields.get("required_rule", {})
        if source.get("quote") and source.get("status") in {
            EvidenceStatus.VERIFIED,
            EvidenceStatus.PARTIAL,
        }:
            partial = structured_evidence(source)
    partial_result = evaluate_rule(partial, profile)[0] if partial else "unknown"
    relaxed_unmet = (
        partial is not None
        and partial_result == "unmet"
        # 일부만 추출된 조건식은 최상위가 all(또는 단일 조건)일 때만 쓴다:
        # 못 본 부분이 AND로 붙는 한 '불충족'은 뒤집히지 않는다.
        and (source.get("status") == EvidenceStatus.VERIFIED or partial.get("operator", "all") == "all")
        and not conflict
        and not table_review
        and not detail_table_review
        and not fields.get("exception_conditions", {}).get("value")
    )
    if relaxed_unmet:
        # 실험(TooLazycat fork): 원문 인용이 붙은 구조화 조건식이 그 자체로 '불충족'이면
        # 같은 any 아래 미해석 대안은 evaluate_rule이 이미 unknown으로 처리하므로 확정한다.
        verdict = "ineligible"
    elif (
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
        "rule": evaluated_rule,
        "rule_source_field": "required_rule" if rule is not None else "eligibility",
        "confirmed_requirements": result,
        "requirements_complete": bool(complete),
        "unconfirmed_conditions": [row for row in checks if row["status"] == "unknown"],
        "exceptions": fields.get("exception_conditions"),
        "attachment_review": table_review,
        "detail_table_review": detail_table_review,
        "unresolved_evidence_fields": unresolved,
        "preferred_conditions": fields.get("preferred_conditions"),
    }


# 실험 설정: off(기존), safe(구조·범위 불확실은 보류 유지), full(시뮬레이션 P2와 같음)
RELAX_INELIGIBLE = os.environ.get("CHIRON_RELAX_INELIGIBLE", "off")
_ALWAYS_HOLD = {
    "EXCEPTION_UNRESOLVED",
    "PROGRAM_SCOPE_UNCLEAR",
    "CORRECTION_UNCONFIRMED",
    "SOURCE_STALE",
    "ATTACHMENT_UNVERIFIED",
    "ATTACHMENT_SCOPE_UNRESOLVED",
    "TABLE_SCOPE_UNRESOLVED",
}
_SAFE_HOLD = _ALWAYS_HOLD | {
    "LIST_STRUCTURE_UNRESOLVED",
    "RULE_SCOPE_UNCONFIRMED",
    "SECTION_BOUNDARY_UNCONFIRMED",
}


def _downgrade_ineligible(coverage, reasons):
    if RELAX_INELIGIBLE == "off":
        return False
    hold = _SAFE_HOLD if RELAX_INELIGIBLE == "safe" else _ALWAYS_HOLD
    return bool(reasons & hold)


def _decision(opportunity, profile, coverage):
    fields = opportunity["evidence"]
    complete = coverage["complete"]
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
    reasons = set(coverage["reasons"])
    if "EVIDENCE_CONFLICT" in reasons:
        verdict.update(status="needs_review", decision="CONFLICTING_EVIDENCE")
    elif verdict["decision"] == "INELIGIBLE" and _downgrade_ineligible(coverage, reasons):
        verdict.update(status="needs_review", decision="NEEDS_VERIFICATION")
    elif RELAX_INELIGIBLE == "off" and verdict["decision"] == "INELIGIBLE" and (
        # An unresolved list item can itself qualify an apparently mandatory clause.
        # With a closed AND, missing numeric context in a separate, known predicate
        # cannot reverse a verified failure of another mandatory predicate.
        "certificate" in coverage
        and (
            not coverage["certificate"]["closed_scope"]
            or "RULE_UNPARSED" in reasons
            or set(coverage["reason_fields"].get("SOURCE_INCOMPLETE", ())) - {"eligibility"}
        )
        or reasons.intersection(
            {
                "RULE_SCOPE_UNCONFIRMED",
                "DOCUMENT_CERTIFICATE_INVALID",
                "LIST_STRUCTURE_UNRESOLVED",
                "SECTION_BOUNDARY_UNCONFIRMED",
                "ATTACHMENT_UNVERIFIED",
                "ATTACHMENT_SCOPE_UNRESOLVED",
                "EXCEPTION_UNRESOLVED",
                "PROGRAM_SCOPE_UNCLEAR",
                "CORRECTION_UNCONFIRMED",
                "SOURCE_STALE",
                "TABLE_SCOPE_UNRESOLVED",
            }
        )
    ):
        verdict.update(status="needs_review", decision="NEEDS_VERIFICATION")
    apply_section_verdict(opportunity, profile, coverage, verdict)
    return verdict


def eligibility(opportunity: dict, profile: dict) -> dict:
    coverage = requirement_completeness(opportunity)
    verdict = _decision(opportunity, profile, coverage)
    explanation = explain_decision(opportunity, profile, verdict, coverage)
    analysis = opportunity.get("notice_analysis", {})
    review = analysis.get("supplement_review")
    if review and "original_required_rule" in analysis:
        # Re-evaluate the same current applicant against both public rule versions.
        # No historical profile or earlier user decision is retained.
        original_fields = dict(opportunity["evidence"])
        original_rule = analysis["original_required_rule"]
        if original_rule:
            original_fields["required_rule"] = original_rule
        else:
            original_fields.pop("required_rule", None)
        previous = opportunity | {
            "evidence": original_fields,
            "requirements_complete": review["requirements_complete_before"],
            "notice_analysis": {"tracks": analysis.get("tracks", [])},
        }
        before = _decision(previous, profile, requirement_completeness(previous))
        explanation["decision_trace"]["supplement_comparison"] = {
            "basis": "same_current_profile",
            "task_sha256": review["task_sha256"],
            "reviewed_at": review["reviewed_at"],
            "before": before["decision"],
            "after": verdict["decision"],
            "changed": before["decision"] != verdict["decision"],
            "condition_result_before": before["confirmed_requirements"],
            "condition_result_after": verdict["confirmed_requirements"],
            "complete_before": before["requirements_complete"],
            "complete_after": verdict["requirements_complete"],
        }
    candidate = verdict["decision"]
    if candidate == "NEEDS_VERIFICATION":
        # A positive individual leaf can occur under NOT or in a failed conjunction.
        # Only the outcome of the *whole* observed expression supports a potential match.
        current = opportunity["evidence"].get(verdict["rule_source_field"]) or {}
        if (
            verdict["confirmed_requirements"] == "met"
            and current.get("status") == EvidenceStatus.VERIFIED
            and not {
                "SOURCE_STALE",
                "EVIDENCE_CONFLICT",
                "CORRECTION_UNCONFIRMED",
                "PROGRAM_SCOPE_UNCLEAR",
                "DOCUMENT_CERTIFICATE_INVALID",
            }.intersection(coverage["reasons"])
        ):
            candidate = "POTENTIALLY_ELIGIBLE"
    verdict["candidate_status"] = candidate
    return verdict | explanation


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
    query: str = "",
) -> list[dict]:
    matches = matches or preference_matcher(profile, experiences)
    clock = clock or datetime.now(UTC)

    if mode not in {"ranked", "eligibility", "semantic"}:
        raise ValueError("Unknown recommendation mode")

    retrieval = {}
    if mode == "semantic":
        from .semantic_retrieval import profile_query, score_titles

        # The service supplies two iterators over one SQLite read snapshot. Plain
        # Python callers may instead pass a list or a single-use iterable.
        if callable(opportunities):
            source = opportunities
            survey, opportunities = source(), source()
        else:
            if iter(opportunities) is opportunities:
                opportunities = list(opportunities)
            survey = iter(opportunities)
        retrieval = score_titles(
            ((row["id"], row["title"]) for row in survey),
            query or profile_query(profile, experiences),
        )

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
            semantic = retrieval.get(opportunity["id"])
            if semantic and query and not semantic["fusion"]:
                continue
            if mode != "eligibility" and not score and not (semantic and semantic["fusion"]):
                # Keep funding candidates visible even for a user with no matching interests.
                funding = funding_classification(opportunity)
                if funding["kind"] not in {"work", "grant", "scholarship"}:
                    continue
            signals = {}
            if semantic:
                # The existing preference score includes category, confirmed experience
                # and goals. Cap its influence so counts do not drown out the query.
                signals["retrieval"] = semantic
                signals["semantic_score"] = (3 * semantic["fusion"] + score / (score + 3)) / 4
            yield {
                **signals,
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
                    if score or (semantic and semantic["fusion"])
                    else "financial_support"
                ),
            }

    def order(candidate):
        return (
            candidate.get("semantic_score", candidate["relevance_score"]) == 0,
            candidate["eligibility"]["status"] != "eligible",
            candidate["eligibility"]["confirmed_requirements"] != "met",
            candidate["availability"] not in {"upcoming", "deadline_time_unknown"},
            -candidate.get("semantic_score", candidate["relevance_score"]),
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
