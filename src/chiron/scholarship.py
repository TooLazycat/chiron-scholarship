"""Scholarship Mode over the shared opportunity store and eligibility engine."""

from datetime import UTC, date, datetime

from .core import KST, EvidenceStatus
from .financial_opportunities import financial_view
from .financial_opportunities import possibly_funding as possibly_funding
from .financial_portfolios import (
    compare_portfolios,
    portfolio_member,
    selected_ids,
)
from .matching import deadline_state, eligibility
from .notice_semantics import review_application_dates
from .qualifications import qualification_snapshot


def application_window(opportunity, clock):
    fields = opportunity["evidence"]
    clock = clock or datetime.now(UTC)
    availability = deadline_state(opportunity, clock)
    if availability in {"closed", "expired", "not_open_yet"}:
        return availability
    if availability in {"capacity_unconfirmed", "rolling_unconfirmed", "deadline_time_unknown"}:
        return availability
    start = fields.get("starts_at", {})
    if (
        availability != "upcoming"
        or start.get("status") != EvidenceStatus.VERIFIED
        or not start.get("value")
    ):
        return "not_confirmed"
    # 시작일만 공개된 당일에는 현재 시각에 접수가 열렸다고 단정할 수 없다.
    if (
        start.get("precision") == "date"
        and start.get("value") == clock.astimezone(KST).date().isoformat()
    ):
        return "not_confirmed"
    if any(
        fields.get(key, {}).get("status") == EvidenceStatus.CONFLICT
        for key in ("opportunity_status", "deadline_mode")
    ):
        return "not_confirmed"
    return "published_window"


def _rank(item, goal, urgent):
    financial = item["financial"]
    kind_matches = (
        goal == "any"
        or (goal == "work" and financial["kind"] == "work")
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
    known_amount = bool(financial["amount"] or financial["hourly_wage"])
    overlap = financial["overlap"]["status"]
    restrictions = overlap in {"restricted", "conflicting_evidence"}
    preference = (not kind_matches, restrictions)
    if urgent:
        return (*preference, *payment_priority, *preparation_priority, not known_amount, item["id"])
    return (*preference, *preparation_priority, *payment_priority, not known_amount, item["id"])


def _bounded_add(bucket, item, *, key, limit):
    # Use an ordered list for these small exposed result pages.
    bucket.append((key, item))
    bucket.sort(key=lambda entry: entry[0])
    if len(bucket) > limit:
        bucket.pop()


def assess_support(opportunity, profile, clock):
    financial = financial_view(opportunity)
    classification = financial["classification"]["status"]
    if classification == "not_applicable":
        return {"decision": "NOT_APPLICABLE"}
    decision = eligibility(opportunity, profile, clock=clock)
    window = application_window(opportunity, clock)
    if window in {"closed", "expired"}:
        reason, group = "closed_or_expired", "excluded"
    elif decision["decision"] == "INELIGIBLE":
        reason, group = "required_condition_unmet", "excluded"
    elif classification != "classified":
        reason, group = "funding_classification_needs_verification", "needs_verification"
    elif (
        financial["kind"] == "work"
        and profile.get("financial_context", {}).get("work_available") is False
    ):
        reason, group = "work_preference", "excluded"
    elif window == "not_open_yet":
        reason, group = "application_not_open_yet", "needs_verification"
    elif window != "published_window":
        reason, group = "application_window_needs_verification", "needs_verification"
    elif decision["decision"] != "ELIGIBLE":
        reason, group = "eligibility_needs_verification", "needs_verification"
    elif financial["overlap"]["status"] in {"restricted", "conflicting_evidence"} or (
        financial["overlap"]["status"] == "unknown"
        and profile.get("financial_context", {}).get("prior_awards")
    ):
        reason, group = "overlap_requires_confirmation", "needs_verification"
    else:
        reason, group = "confirmed_conditions_and_published_window", "eligible"
    return {
        "id": opportunity["id"],
        "title": opportunity["title"],
        "official_url": opportunity["official_url"],
        "canonical_url": opportunity["canonical_url"],
        "last_observed_at": opportunity["last_observed_at"],
        "starts_at": opportunity["evidence"].get("starts_at"),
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


def compare_support(
    opportunities,
    profile,
    *,
    limit=10,
    urgent=False,
    clock=None,
    group="all",
    anchor=None,
    compare_ids=None,
):
    clock = clock or datetime.now(UTC)
    profile = qualification_snapshot(profile, clock)
    requested = selected_ids(compare_ids) if compare_ids is not None else set()
    members = {}
    goal = profile.get("financial_context", {}).get("support_goal", "any")
    buckets = {key: [] for key in ("eligible", "needs_verification", "excluded", "loans")}
    after_key = None
    if anchor is not None:
        previous = assess_support(anchor, profile, clock)
        if (
            previous["decision"] == "NOT_APPLICABLE"
            or ("loans" if previous["financial"]["kind"] == "loan" else previous["group"]) != group
        ):
            raise ValueError("Cursor does not belong to this scholarship group")
        after_key = _rank(previous, goal, urgent)
    counts = dict.fromkeys(buckets, 0)
    nominal, uncertain, restricted, paid_when, wage_estimates, unclassified = 0, 0, 0, 0, 0, 0
    for opportunity in opportunities:
        item = assess_support(opportunity, profile, clock)
        if item["decision"] == "NOT_APPLICABLE":
            if opportunity["id"] in requested and "internship" in opportunity["categories"]:
                members[opportunity["id"]] = portfolio_member(
                    opportunity,
                    {
                        "decision": eligibility(opportunity, profile, clock=clock)["decision"],
                        "window": application_window(opportunity, clock),
                        "financial": {"kind": "internship", "amount": None},
                    },
                )
            continue
        financial = item["financial"]
        if item["id"] in requested:
            members[item["id"]] = portfolio_member(opportunity, item)
        bucket = "loans" if financial["kind"] == "loan" else item["group"]
        counts[bucket] += 1
        if group in {"all", bucket}:
            key = _rank(item, goal, urgent)
            if after_key is None or key > after_key:
                _bounded_add(buckets[bucket], item, key=key, limit=limit + 1)
        if bucket in {"eligible", "needs_verification"}:
            if financial["classification"]["status"] != "classified":
                unclassified += financial["amount_evidence"] is not None
                continue
            nominal += (
                financial["kind"] in {"scholarship", "grant"} and financial["amount"] is not None
            )
            uncertain += financial["amount"] is None and financial["hourly_wage"] is None
            restricted += financial["overlap"]["status"] in {"restricted", "conflicting_evidence"}
            paid_when += financial["payment"] is not None
            wage_estimates += financial["earnings_estimate"] is not None
    return {
        **{name: [item for _, item in bucket[:limit]] for name, bucket in buckets.items()},
        "next_after_id": {
            name: bucket[limit - 1][1]["id"] if len(bucket) > limit else None
            for name, bucket in buckets.items()
        },
        "counts": counts,
        "value_summary": {
            "observed_award_amounts": nominal,
            "unclassified_amount_observations": unclassified,
            "amounts_needing_verification": uncertain,
            "restricted_or_conflicting_awards": restricted,
            "observed_payment_dates": paid_when,
            "work_estimates": wage_estimates,
        },
        **({"portfolios": compare_portfolios(members, requested, profile)} if requested else {}),
        "checked_at": clock.isoformat(),
        "scope": "stored_public_observations",
        "payout_total": None,
    }


def closing_between(opportunity, clock, closing_by):
    field = review_application_dates(opportunity["evidence"]).get("deadline_at", {})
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
