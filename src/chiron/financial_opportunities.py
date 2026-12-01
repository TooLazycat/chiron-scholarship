"""Financial comparisons over public evidence. Never combine prospective benefits."""

import re
from decimal import Decimal
from urllib.parse import urlsplit

from .core import EvidenceStatus, public_url

_AMT = r"\d{1,9}(?:,\d{3})*(?:\.\d{1,3})?\s*(?:만|천)?\s*원"
_SINGLE = re.compile(rf"(?:(?P<bound>최소|최대|정액)\s*)?(?P<amount>{_AMT})\s*(?:/|당)?\s*$")
_RANGE = re.compile(rf"(?P<low>{_AMT})\s*(?:~|～|[-–]|부터)\s*(?P<high>{_AMT})(?:\s*까지)?$")
_PERIOD = re.compile(
    r"^(매월|월|학기당|매학기|연간|매년|1회|일회성|일시|시급|시간당)\s*(?:[:：]\s*)?"
)
_PAYMENT_PERIODS = {
    "매월": "month",
    "월": "month",
    "학기당": "term",
    "매학기": "term",
    "연간": "year",
    "매년": "year",
    "1회": "once",
    "일회성": "once",
    "일시": "once",
    "시급": "hour",
    "시간당": "hour",
}
SCHOLARSHIP_CATEGORIES = frozenset(
    {"scholarship", "financial_support", "student_work", "student_loan"}
)


def money_amount(value: str) -> int | None:
    value = value.replace(",", "").replace(" ", "")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(만|천)?원", value)
    if not match:
        return None
    number = Decimal(match[1]) * {None: 1, "만": 10000, "천": 1000}[match[2]]
    if number != number.to_integral_value() or not 0 < number <= 1_000_000_000:
        return None
    return int(number)


def money_range(text: str, *, default_period=None) -> dict | None:
    text = text.strip().rstrip(".").strip()
    period = default_period
    if prefix := _PERIOD.match(text):
        period = _PAYMENT_PERIODS[prefix[1]]
        text = text[prefix.end() :]
    if match := _RANGE.fullmatch(text):
        low, high = money_amount(match["low"]), money_amount(match["high"])
    elif match := _SINGLE.fullmatch(text):
        amount = money_amount(match["amount"])
        low = None if match["bound"] == "최대" else amount
        high = None if match["bound"] == "최소" else amount
    else:
        return None
    if (low is None and high is None) or (low is not None and high is not None and low > high):
        return None
    return {"currency": "KRW", "min": low, "max": high, "period": period}


def observed(fields, name):
    item = fields.get(name)
    return (
        item
        if item and item.get("quote") and item.get("status") == EvidenceStatus.VERIFIED
        else None
    )


def funding_kind(opportunity):
    fields = opportunity["evidence"]
    title = opportunity["title"]
    categories = set(opportunity["categories"])
    declaration = (observed(fields, "funding_type") or {}).get("value", "")
    text = f"{title} {declaration}"
    if "student_loan" in categories or re.search(r"학자금\s*대출|생활비\s*대출|대출\s*사업", text):
        return "loan"
    if "student_work" in categories or re.search(r"근로\s*장학|근로\s*학생", text):
        return "work"
    if "financial_support" in categories or re.search(
        r"생활비\s*지원(?:금|사업)?|생활\s*지원금", text
    ):
        return "grant"
    if "scholarship" in categories or re.search(r"장학금|장학생|장학\s*지원", text):
        return "scholarship"
    return None


def financial_view(opportunity) -> dict:
    """Separate verified figures, missing fields, and illustrative work ceilings."""
    fields = opportunity["evidence"]
    kind = funding_kind(opportunity)
    cost = observed(fields, "support_amount")
    fixed_amount = money_range(cost["value"]) if cost else None
    wage = observed(fields, "hourly_wage")
    hourly = money_range(wage["value"], default_period="hour") if wage else None
    hours = observed(fields, "work_hours")
    limits = None
    if (
        hours
        and (
            cap := re.fullmatch(
                r"(주|월|학기|전체|총)\s*(?:최대\s*)?(\d{1,3})\s*시간(?:\s*(?:이하|이내|한도))?",
                hours["value"],
            )
        )
        and 0 < int(cap[2]) <= (168 if cap[1] == "주" else 500)
    ):
        limits = {
            "hours": int(cap[2]),
            "period": {"주": "week", "월": "month", "학기": "term"}.get(cap[1], "total"),
            "evidence": hours,
        }
    payment = observed(fields, "first_payday" if kind == "work" else "payment_date")
    overlap = observed(fields, "overlap_policy")
    overlap_state = "unknown"
    if overlap:
        raw = overlap["value"]
        if re.search(r"불가|제외|제한|중복.{0,10}금지", raw):
            overlap_state = "restricted"
        elif re.fullmatch(r"(?:중복\s*(?:수혜|지원)\s*)?(?:가능|허용)[.!]?", raw):
            overlap_state = "explicitly_allowed"
    if fields.get("overlap_policy", {}).get("status") == EvidenceStatus.CONFLICT:
        overlap_state = "conflicting_evidence"
    purpose = observed(fields, "support_purpose")
    value = (purpose or {}).get("value", "")
    if "등록금" in value and "생활비" not in value:
        target = "tuition"
    elif "생활비" in value and "등록금" not in value:
        target = "living"
    else:
        target = "unknown"
    declared_period = observed(fields, "payment_cycle")
    if fixed_amount and fixed_amount["period"] is None and declared_period:
        fixed_amount["period"] = _PAYMENT_PERIODS.get(declared_period["value"].strip())
    earnings = None
    if kind == "work" and hourly and hourly["min"] == hourly["max"] and hourly["min"] and limits:
        earnings = {
            "gross_ceiling_krw_if_all_hours_worked": hourly["min"] * limits["hours"],
            "period": limits["period"],
            "assumed_hours": limits["hours"],
            "hourly_rate_krw": hourly["min"],
            "guaranteed": False,
        }
    method = observed(fields, "application_method")
    url = None
    if link := observed(fields, "application_url"):
        try:
            url = public_url(link["value"], https_only=True)
            if urlsplit(url).hostname is None:
                url = None
        except ValueError:
            pass
    return {
        "kind": kind,
        "purpose": target,
        "amount": fixed_amount,
        "amount_evidence": cost,
        "payment": payment,
        "payment_cycle": declared_period,
        "overlap": {"status": overlap_state, "evidence": overlap},
        "hourly_wage": hourly,
        "hourly_wage_evidence": wage,
        "hours_limit": limits,
        "earnings_estimate": earnings,
        "headcount": observed(fields, "headcount"),
        "repayment": observed(fields, "repayment_conditions"),
        "work_period": [
            observed(fields, key) for key in ("activity_starts_at", "activity_ends_at")
        ],
        "documents": observed(fields, "documents"),
        "method": method,
        "application_url": url,
        "requires_verification": [
            name
            for name, fact in (
                ("support_amount", hourly if kind == "work" else fixed_amount),
                ("payment", payment),
                (
                    "overlap_policy",
                    overlap_state != "unknown" and overlap_state != "conflicting_evidence",
                ),
                ("application_method", method or url),
                ("documents", observed(fields, "documents")),
                ("work_hours", limits if kind == "work" else True),
            )
            if not fact
        ],
    }
