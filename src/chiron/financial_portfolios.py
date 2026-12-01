"""Compare simultaneous application and award rules in a user-selected shortlist."""

import re
from itertools import combinations

from .core import EvidenceStatus

_LIMIT = 5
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
    if window == "published_window" and not all(
        _same_document(opportunity, fields.get(name, {})) for name in ("starts_at", "deadline_at")
    ):
        window = "not_confirmed"
    return {
        "id": opportunity["id"],
        "eligibility": decision,
        "window": window,
        "kind": financial["kind"],
        "purpose": exact_purpose,
        "purpose_evidence": purpose if exact_purpose else None,
        "one_off_amount_krw": nominal,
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


def compare_portfolios(members, requested, profile):
    if members.keys() != requested:
        raise ValueError("Each compare_ids entry must identify a stored financial opportunity")
    eligible_types = {"scholarship", "grant"}
    if any(item["kind"] not in eligible_types for item in members.values()):
        raise ValueError("Choose classified scholarships or grants for a portfolio")
    history = profile.get("financial_context", {}).get("prior_awards")
    rows = []
    ordered = sorted(members.values(), key=lambda item: item["id"])
    for size in range(2, len(ordered) + 1):
        for subset in combinations(ordered, size):
            applications = _joint_status(subset, "applications", history)
            awards = _joint_status(subset, "awards", history)
            amounts = [item["one_off_amount_krw"] for item in subset]
            nominal = None
            if applications == awards == "compatible" and all(
                amount is not None for amount in amounts
            ):
                nominal = sum(amounts)
            rows.append(
                {
                    "ids": [item["id"] for item in subset],
                    "simultaneous_applications": applications,
                    "simultaneous_awards_if_selected": awards,
                    "stated_one_off_total_krw_if_all_awarded": nominal,
                }
            )
    return {
        "scope": "selected_notices_and_published_terms",
        "existing_award_terms_need_review": history != [],
        "members": ordered,
        "combinations": rows,
    }
