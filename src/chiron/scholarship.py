"""Scholarship Mode over the shared opportunity store and eligibility engine."""

from datetime import UTC, date, datetime

from .core import KST, EvidenceStatus
from .financial_opportunities import SCHOLARSHIP_CATEGORIES, financial_view
from .matching import deadline_state, eligibility


def application_window(opportunity, clock):
    fields = opportunity["evidence"]
    availability = deadline_state(opportunity, clock)
    if availability in {"closed", "expired", "not_open_yet"}:
        return availability
    if availability in {"capacity_unconfirmed", "rolling_unconfirmed", "deadline_time_unknown"}:
        return availability
    start = fields.get("starts_at", {})
    if availability != "upcoming" or start.get("status") != EvidenceStatus.VERIFIED:
        return "not_confirmed"
    return "published_window"


def _rank(item, goal, urgent):
    financial = item["financial"]
    kind_matches = (
        goal == "any"
        or (goal == "work" and financial["kind"] == "work")
        or (goal == "living" and financial["kind"] == "grant")
        or goal == financial["purpose"]
    )
    payment = financial["payment"] or {}
    date_key = (payment.get("value") or "9999-12-31")[:10]
    documentation = item["preparation"]
    # Award ceilings across hourly, monthly and term units are displayed separately.
    payment_priority = (not payment, date_key)
    preparation_priority = (
        documentation["required_documents"] is None,
        documentation["official_questions"],
    )
    if urgent:
        return (not kind_matches, *payment_priority, *preparation_priority, item["id"])
    return (not kind_matches, *preparation_priority, *payment_priority, item["id"])


def _bounded_add(bucket, item, *, key, limit):
    # Use an ordered list for these small exposed result pages.
    bucket.append((key, item))
    bucket.sort(key=lambda entry: entry[0])
    if len(bucket) > limit:
        bucket.pop()


def assess_support(opportunity, profile, clock):
    financial = financial_view(opportunity)
    if financial["kind"] is None:
        return {"decision": "NOT_APPLICABLE"}
    decision = eligibility(opportunity, profile)
    window = application_window(opportunity, clock)
    if decision["decision"] == "INELIGIBLE":
        reason = "required_condition_unmet"
        group = "excluded"
    elif window in {"closed", "expired"}:
        reason, group = "closed_or_expired", "excluded"
    elif (
        financial["kind"] == "work"
        and profile.get("financial_context", {}).get("work_available") is False
    ):
        reason, group = "work_preference", "excluded"
    elif window != "published_window":
        reason, group = "application_window_needs_verification", "needs_verification"
    elif decision["decision"] != "ELIGIBLE":
        reason, group = "eligibility_needs_verification", "needs_verification"
    elif financial["overlap"]["status"] in {"restricted", "conflicting_evidence"}:
        reason, group = "overlap_requires_confirmation", "needs_verification"
    else:
        reason, group = "confirmed_conditions_and_published_window", "eligible"
    return {
        "id": opportunity["id"],
        "title": opportunity["title"],
        "official_url": opportunity["official_url"] or opportunity["canonical_url"],
        "decision": decision["decision"],
        "eligibility": decision,
        "group": group,
        "reason": reason,
        "window": window,
        "deadline": opportunity["evidence"].get("deadline_at"),
        "financial": financial,
        "preparation": {
            "required_documents": financial["documents"],
            "official_questions": sum(q["basis"] == "official" for q in opportunity["questions"]),
        },
        "selection_probability": None,
        "source_context": opportunity["freshness"],
    }


def compare_support(opportunities, profile, *, limit=10, urgent=False, clock=None):
    clock = clock or datetime.now(UTC)
    goal = profile.get("financial_context", {}).get("support_goal", "any")
    buckets = {key: [] for key in ("eligible", "needs_verification", "excluded", "loans")}
    counts = dict.fromkeys(buckets, 0)
    nominal, uncertain, restricted, paid_when, wage_estimates = 0, 0, 0, 0, 0
    for opportunity in opportunities:
        item = assess_support(opportunity, profile, clock)
        if item["decision"] == "NOT_APPLICABLE":
            continue
        financial = item["financial"]
        group = "loans" if financial["kind"] == "loan" else item["group"]
        counts[group] += 1
        _bounded_add(buckets[group], item, key=_rank(item, goal, urgent), limit=limit)
        if group in {"eligible", "needs_verification"}:
            nominal += financial["amount"] is not None
            uncertain += financial["amount"] is None and financial["hourly_wage"] is None
            restricted += financial["overlap"]["status"] in {"restricted", "conflicting_evidence"}
            paid_when += financial["payment"] is not None
            wage_estimates += financial["earnings_estimate"] is not None
    return {
        **{name: [item for _, item in bucket] for name, bucket in buckets.items()},
        "counts": counts,
        "value_summary": {
            "observed_award_amounts": nominal,
            "amounts_needing_verification": uncertain,
            "restricted_or_conflicting_awards": restricted,
            "observed_payment_dates": paid_when,
            "work_estimates": wage_estimates,
        },
        "checked_at": clock.isoformat(),
        "scope": "stored_public_observations",
        "payout_total": None,
    }


def closing_between(opportunity, clock, closing_by):
    field = opportunity["evidence"].get("deadline_at", {})
    if field.get("status") != EvidenceStatus.VERIFIED or deadline_state(opportunity, clock) in {
        "expired",
        "closed",
    }:
        return False
    value = field["value"]
    day = (
        datetime.fromisoformat(value).astimezone(KST).date()
        if field["precision"] == "datetime"
        else date.fromisoformat(value)
    )
    return clock.astimezone(KST).date() <= day <= closing_by


def possibly_funding(title, categories, details=()):
    if SCHOLARSHIP_CATEGORIES.intersection(categories):
        return True
    return any(
        word in text
        for text in (title, *details)
        for word in ("장학", "생활비", "생활 지원금", "근로학생", "학자금")
    )
