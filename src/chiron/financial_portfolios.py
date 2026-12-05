"""Compare simultaneous application and award rules in a user-selected shortlist."""

import re
from datetime import date, datetime
from itertools import combinations

from .core import KST, EvidenceStatus
from .portfolio_schedule import attendance_terms, compare_attendance

_LIMIT = 5
_WINDOW_EVIDENCE = {
    "published_window": ("starts_at", "deadline_at"),
    "expired": ("deadline_at",),
    "not_open_yet": ("starts_at",),
    "closed": ("opportunity_status",),
}
_STAGES = {"applications": "joint_application_policy", "awards": "joint_award_policy"}
_STAGE_WORDS = {"applications": r"(?:신청|지원)", "awards": r"(?:수혜|수령|지급)"}
_ALLOW = r"(?:가능|허용|제한\s*없음)"
_FORBID = r"(?:불가|불가능|금지)"
_EXCEPTION = r"\s*\(단,\s*동일\s*목적\s*중복\s*수혜\s*(?:불가|금지)\)"


def selected_ids(ids):
    if (
        not isinstance(ids, list)
        or not 2 <= len(ids) <= _LIMIT
        or not all(isinstance(key, str) and re.fullmatch(r"[0-9a-f]{32}", key) for key in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError(f"Use 2–{_LIMIT} distinct stored opportunity IDs for compare_ids")
    return set(ids)


def _same_document(opportunity, field):
    title = opportunity["evidence"].get("title", {})
    return (
        field.get("status") == title.get("status") == EvidenceStatus.VERIFIED
        and opportunity["official_url"]
        and field.get("url") == title.get("url") == opportunity["official_url"]
        and field.get("content_sha256")
        and field["content_sha256"] == title.get("content_sha256")
        and field.get("locator")
        and field.get("quote")
        and field.get("observed_at")
    )


def _exact_label_value(opportunity, field):
    if not _same_document(opportunity, field):
        return False
    parts = re.split(r"[:：]", field["quote"], maxsplit=1)
    return len(parts) == 2 and parts[1].strip() == field.get("value")


def _policy(opportunity, stage):
    fields = opportunity["evidence"]
    field = fields.get(_STAGES[stage]) or fields.get("overlap_policy", {})
    if (
        not _same_document(opportunity, field)
        or not field.get("value")
        or field["value"] not in field["quote"]
        or any(name.startswith("application_scope_") for name in fields)
    ):
        return {"rule": "unknown", "evidence": None}
    text = field["quote"].strip().rstrip(".").strip()
    # Only interpret a complete, narrowly labelled declaration. Extra clauses require review.
    head = r"중복\s*" + _STAGE_WORDS[stage] + r"(?:\s*여부)?\s*[:：]?\s*"
    if re.fullmatch(head + _ALLOW, text) or re.fullmatch(
        r"중복\s*" + _STAGE_WORDS[stage] + r"\s*제한\s*[:：]?\s*없음", text
    ):
        rule = "allowed"
    elif re.fullmatch(head + _FORBID, text):
        rule = "forbidden"
    elif stage == "awards" and re.fullmatch(head + _ALLOW + _EXCEPTION, text):
        rule = "forbid_same_purpose"
    elif re.fullmatch(r"중복\s*(?:지원|신청)\s*[:：]?\s*가능하나\s*중복\s*수혜\s*불가", text):
        rule = "allowed" if stage == "applications" else "forbidden"
    else:
        rule = "unknown"
    return {"rule": rule, "evidence": field}


def split_award_evidence(opportunity):
    """Resolve the legacy combined field only when separate, same-document labels exist."""
    fields = opportunity["evidence"]
    legacy = fields.get("overlap_policy", {})
    if not {"joint_award_policy", "joint_application_policy"} <= fields.keys():
        return None
    application = fields["joint_application_policy"]
    if (
        not _same_document(opportunity, application)
        or legacy.get("content_sha256") != application["content_sha256"]
    ):
        return None
    if any(
        row.get("content_sha256") != application["content_sha256"]
        or row.get("url") != application["url"]
        for row in legacy.get("alternatives", [])
    ):
        return None
    policy = _policy(opportunity, "awards")
    status = {
        "allowed": "explicitly_allowed",
        "forbidden": "restricted",
        "forbid_same_purpose": "restricted",
    }.get(policy["rule"])
    return (status, policy["evidence"]) if status else None


def _fixed_payment_day(opportunity, attendance):
    fields = opportunity["evidence"]
    if any(name.startswith("application_scope_") for name in fields):
        return None
    field = fields.get("payment_date", {})
    deadline = fields.get("deadline_at", {})
    if not (_same_document(opportunity, field) and _same_document(opportunity, deadline)):
        return None
    if field.get("precision") != "date":
        return None
    match = re.fullmatch(
        r"(?:지급|입금)\s*(?:일자|일)\s*[:：]\s*(\d{4})[-.](\d{1,2})[-.](\d{1,2})",
        field["quote"].strip(),
    )
    if not match:
        return None
    try:
        day = date(*map(int, match.groups()))
        for interval in attendance["intervals"]:
            if interval["role"] == "interview":
                finishes = datetime.fromisoformat(interval["end"]).astimezone(KST).date()
                if day < finishes:
                    return None
        milestones = [deadline]
        if result := fields.get("result_at"):
            if not _same_document(opportunity, result):
                return None
            milestones.append(result)
        for milestone in milestones:
            if milestone.get("precision") == "date":
                starts = date.fromisoformat(milestone.get("value"))
            elif milestone.get("precision") == "datetime":
                moment = datetime.fromisoformat(milestone.get("value"))
                if moment.tzinfo is None:
                    return None
                starts = moment.astimezone(KST).date()
            else:
                return None
            if day < starts:
                return None
    except (TypeError, ValueError):
        return None
    return day.isoformat() if day.isoformat() == field.get("value") else None


def portfolio_member(opportunity, assessment):
    fields = opportunity["evidence"]
    purpose = fields.get("support_purpose", {})
    exact_purpose = None
    if _exact_label_value(opportunity, purpose):
        exact_purpose = {"등록금": "tuition", "생활비": "living"}.get(purpose["value"])
    financial = assessment["financial"]
    amount_fact = fields.get("support_amount", {})
    amount = financial["amount"]
    nominal = None
    if (
        financial["kind"] in {"scholarship", "grant"}
        and "repayment_conditions" not in fields
        and _exact_label_value(opportunity, amount_fact)
        and amount
        and amount["period"] == "once"
        and amount["min"] == amount["max"]
    ):
        # A separately sourced cycle cannot promote an amount into a one-off total.
        cycle = fields.get("payment_cycle")
        if not cycle or (
            _exact_label_value(opportunity, cycle) and cycle["value"] in {"1회", "일회성", "일시"}
        ):
            nominal = amount["min"]
    decision = assessment["decision"]
    if decision in {"INELIGIBLE", "ELIGIBLE"}:
        required = ("eligibility", "required_rule", "required_conditions", "excluded_conditions")
        if not fields.get("eligibility", {}).get("value") or any(
            not _same_document(opportunity, fields[name])
            for name in required
            if fields.get(name, {}).get("value")
        ):
            decision = "NEEDS_VERIFICATION"
    window = assessment["window"]
    if any(
        not _same_document(opportunity, fields.get(name, {}))
        for name in _WINDOW_EVIDENCE.get(window, ())
    ):
        window = "not_confirmed"
    kind = financial["kind"]
    award_scheme = kind in {"grant", "scholarship"} or (
        kind == "work"
        and any(
            _same_document(opportunity, fields.get(key, {}))
            and re.search(r"근로\s*장학(?:금|생)?", fields[key].get("value") or "")
            for key in ("title", "funding_type")
        )
    )
    attendance = attendance_terms(fields, lambda field: _same_document(opportunity, field))
    return {
        "id": opportunity["id"],
        "eligibility": decision,
        "window": window,
        "kind": kind,
        "award_scheme": award_scheme,
        "published_terms": {
            name: fields[name]
            for name in (
                "deadline_at",
                "result_at",
                "support_amount",
                "payment_date",
                "first_payday",
                "payment_cycle",
                "work_hours",
                "hourly_wage",
                "compensation",
                "repayment_conditions",
            )
            if _same_document(opportunity, fields.get(name, {}))
        },
        "attendance": attendance,
        "purpose": exact_purpose,
        "purpose_evidence": purpose if exact_purpose else None,
        "one_off_amount_krw": nominal,
        "fixed_payment_day": _fixed_payment_day(opportunity, attendance),
        "amount_evidence": amount_fact if nominal is not None else None,
        **{stage: _policy(opportunity, stage) for stage in _STAGES},
    }


def _joint_status(members, stage, award_history):
    unknown = stage == "awards" and award_history != []
    for item in members:
        rule = item[stage]["rule"]
        if (
            item["eligibility"] == "INELIGIBLE"
            or item["window"] in {"expired", "closed", "not_open_yet"}
            or rule == "forbidden"
        ):
            return "incompatible"
        if (
            item["eligibility"] != "ELIGIBLE"
            or item["window"] != "published_window"
            or rule == "unknown"
        ):
            unknown = True
        if rule == "forbid_same_purpose":
            for other in members:
                if other is item:
                    continue
                if not item["purpose"] or not other["purpose"]:
                    unknown = True
                elif item["purpose"] == other["purpose"]:
                    return "incompatible"
    return "needs_verification" if unknown else "compatible"


def _combination_rules(subset, history):
    awards = tuple(item for item in subset if item["award_scheme"])
    if len(awards) == len(subset):
        return _joint_status(awards, "applications", history), _joint_status(
            awards, "awards", history
        )
    # An award's duplicate-application clause may only govern other award schemes.
    blocked = any(
        item["eligibility"] == "INELIGIBLE"
        or item["window"] in {"expired", "closed", "not_open_yet"}
        for item in subset
    ) or (len(awards) > 1 and _joint_status(awards, "applications", history) == "incompatible")
    application = "incompatible" if blocked else "needs_verification"
    if any(item["kind"] == "internship" for item in subset):
        receipt = "not_applicable"
    elif len(awards) > 1 and _joint_status(awards, "awards", history) == "incompatible":
        receipt = "incompatible"
    else:
        receipt = "needs_verification"
    return application, receipt


def _living_award_maxima(members, rows, history):
    # Dates and amounts refer to award terms. Actual selection and receipt remain conditional.
    dated = {
        item["id"]: item
        for item in members
        if history == []
        and item["eligibility"] == "ELIGIBLE"
        and item["window"] == "published_window"
        and item["purpose"] == "living"
        and item["fixed_payment_day"]
        and item["one_off_amount_krw"] is not None
        and item["one_off_amount_krw"] > 0
        and compare_attendance([item])["status"] == "no_overlap_in_published_intervals"
    }
    groups = [[key] for key in dated]
    groups.extend(
        row["ids"]
        for row in rows
        if all(key in dated for key in row["ids"])
        and row["simultaneous_applications"]
        == row["simultaneous_awards_if_selected"]
        == "compatible"
        and row["attendance"]["status"] == "no_overlap_in_published_intervals"
    )
    timeline = []
    for day in sorted({item["fixed_payment_day"] for item in dated.values()}):
        maximum, ties = 0, []
        for group in groups:
            if any(dated[key]["fixed_payment_day"] > day for key in group):
                continue
            total = sum(dated[key]["one_off_amount_krw"] for key in group)
            if total > maximum:
                maximum, ties = total, [group]
            elif total == maximum:
                ties.append(group)
        timeline.append({"by_kst_date": day, "conditional_amount_krw": maximum, "options": ties})
    return timeline


def qualification_award_review(profile, assessment):
    """Summarize only stored records in the notice's explicit program/purpose and term."""
    records = [r for r in profile.get("qualification_records", []) if r["kind"] == "scholarship"]
    review = []
    for check in assessment.get("checks", []):
        kind, term = check["kind"], check.get("term")
        if kind not in {"prior_award", "prior_award_type"} or not term:
            continue
        target = check["value"].strip().casefold()
        matches = [
            r
            for r in records
            if r["details"].get("term") == term
            and r["status"] != "withdrawn"
            and (
                r["name"].strip().casefold() == target
                if kind == "prior_award"
                else r["details"].get("category") == target
            )
        ]
        if not matches:
            continue
        confirmed = [r["details"] for r in matches if r["effective_status"] == "confirmed"]
        receipts = [r for r in confirmed if r["award_status"] == "received"]
        review.append(
            {
                "condition_path": check["path"],
                "term": term,
                "scope": kind,
                "receipt_recorded": bool(receipts),
                "selection_recorded": any(r["award_status"] == "selected" for r in confirmed),
                "receipt_amount_recorded": any(r.get("amount") is not None for r in receipts),
                "restrictions_to_review": any(r.get("restrictions") for r in receipts),
                "record_conflict": any(r["effective_status"] == "conflicting" for r in matches),
            }
        )
    return review


def _award_history_for_comparison(profile):
    # A previously empty inventory cannot override a later receipt or contradictory evidence.
    # An open-ended personal list never establishes that the user has no awards.
    history = profile.get("financial_context", {}).get("prior_awards")
    if history == [] and any(
        r["kind"] == "scholarship"
        and r["status"] != "withdrawn"
        and (
            r["effective_status"] in {"conflicting", "unknown", "expired"}
            or r["effective_status"] == "confirmed"
            and r["details"]["award_status"] in {"received", "cancelled", "withdrawn"}
        )
        for r in profile.get("qualification_records", [])
    ):
        return None
    return history


def compare_portfolios(members, requested, profile):
    if members.keys() != requested:
        raise ValueError(
            "Each compare_ids entry must identify a stored funding or internship opportunity"
        )
    eligible_types = {"scholarship", "grant", "work", "internship"}
    if any(item["kind"] not in eligible_types for item in members.values()):
        raise ValueError(
            "Choose classified scholarships, grants, student work or internships for a portfolio"
        )
    history = _award_history_for_comparison(profile)
    rows = []
    ordered = sorted(members.values(), key=lambda item: item["id"])
    for size in range(2, len(ordered) + 1):
        for subset in combinations(ordered, size):
            applications, awards = _combination_rules(subset, history)
            attendance = compare_attendance(subset)
            amounts = [item["one_off_amount_krw"] for item in subset]
            nominal = None
            if (
                applications == awards == "compatible"
                and attendance["status"] != "overlap"
                and all(amount is not None for amount in amounts)
            ):
                nominal = sum(amounts)
            rows.append(
                {
                    "ids": [item["id"] for item in subset],
                    "simultaneous_applications": applications,
                    "attendance": attendance,
                    "simultaneous_awards_if_selected": awards,
                    "stated_one_off_total_krw_if_all_awarded": nominal,
                }
            )
    return {
        "scope": "selected_notices_and_published_terms",
        "existing_award_terms_need_review": history != [],
        "members": ordered,
        "combinations": rows,
        "conditional_living_award_maxima": _living_award_maxima(ordered, rows, history),
    }
