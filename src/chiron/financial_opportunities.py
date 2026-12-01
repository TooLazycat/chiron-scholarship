"""Financial comparisons over public evidence. Never combine prospective benefits."""

import re
import unicodedata
from decimal import Decimal
from urllib.parse import urlsplit

from .core import EvidenceStatus, public_url
from .financial_portfolios import split_award_evidence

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
        if low is None or high is None:
            return None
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


_INTEREST_SUBSIDY = re.compile(r"대출\s*이자\s*(?:면제|지원|보전|대납)(?:\s*장학금)?")
_FUNDING_TYPES = (
    ("loan", re.compile(r"(?:학자금|생활비|등록금|학생)\s*대출|대출\s*(?:사업|지원)")),
    ("work", re.compile(r"근로\s*(?:장학(?:금|생)?|학생)|(?:학생|교내)\s*근로|국가근로")),
    (
        "grant",
        re.compile(
            r"(?:생활(?:비|안정)|주거비|월세|교통비|교육비|학업장려비)\s*(?:성?\s*지원|보조|장려)|생활\s*지원금|학업장려금"
        ),
    ),
    ("scholarship", re.compile(r"장학금|장학생|장학\s*(?:사업|지원|선발|모집)")),
)
_FUNDING_HINT = re.compile(
    r"장학|학자금|생활비|(?:생활\s*안정|주거비|등록금)\s*(?:사업|지원|보조|감면)"
)

_CATEGORY_KINDS = {
    "student_loan": "loan",
    "student_work": "work",
    "financial_support": "grant",
    "scholarship": "scholarship",
}


def _text_kinds(text):
    text = unicodedata.normalize("NFC", text)
    kinds = set()
    if _INTEREST_SUBSIDY.search(text):
        kinds.add("grant")
        text = _INTEREST_SUBSIDY.sub(" ", text)
    for kind, pattern in _FUNDING_TYPES:
        if pattern.search(text):
            kinds.add(kind)
            text = pattern.sub(" ", text)
    if len(kinds) > 1 and not re.search(r"및|또는|[과와]\s|[/+,]", text):
        kinds.discard("scholarship")
    return kinds


def possibly_funding(title, categories, details=()):
    """Cheap title/category discovery; funding and purpose field presence also selects a row."""
    return bool(SCHOLARSHIP_CATEGORIES.intersection(categories)) or any(
        _text_kinds(text) or _FUNDING_HINT.search(unicodedata.normalize("NFC", text))
        for text in (title, *details)
    )


def funding_classification(opportunity):
    """Discover funding notices without treating partial hints as verified program types."""
    fields = opportunity["evidence"]
    type_field = fields.get("funding_type", {})
    declarations = _text_kinds(type_field.get("value") or "")
    titles = _text_kinds(opportunity["title"])
    categories = set(opportunity["categories"])
    labels = {_CATEGORY_KINDS[name] for name in categories & SCHOLARSHIP_CATEGORIES}
    if type_field.get("status") == EvidenceStatus.CONFLICT:
        return {"status": "conflicting_evidence", "kind": None, "basis": "funding_type"}
    if len(declarations) > 1 or len(titles) > 1:
        return {"status": "needs_verification", "kind": None, "basis": "multiple_program_kinds"}
    declared = next(iter(declarations), None)
    title = next(iter(titles), None)
    trusted_type = declared if observed(fields, "funding_type") else None
    kinds = {kind for kind in (trusted_type, title, *labels) if kind}
    if not trusted_type and declared == "loan" and kinds and kinds != {"loan"}:
        return {"status": "needs_verification", "kind": None, "basis": "unverified_loan_type"}
    if len(kinds) > 1:
        # A scholarship may be awarded as work or a grant. Loan/grant contradictions
        # need source verification before showing an amount as non-repayable.
        kinds.discard("scholarship")
    if len(kinds) > 1:
        return {
            "status": "conflicting_evidence",
            "kind": None,
            "basis": "funding_type_title_or_category",
        }
    if kinds:
        kind = next(iter(kinds))
        basis = "funding_type" if trusted_type == kind else "title" if title == kind else "category"
        return {"status": "classified", "kind": kind, "basis": basis}
    purpose = unicodedata.normalize("NFC", fields.get("support_purpose", {}).get("value") or "")
    hint = (
        _FUNDING_HINT.search(unicodedata.normalize("NFC", opportunity["title"]))
        or declared
        or _text_kinds(purpose)
        or re.search(r"장학|학자금|생활비|등록금|주거비", purpose)
    )
    if hint or type_field.get("value"):
        return {"status": "needs_verification", "kind": None, "basis": "funding_hint"}
    return {"status": "not_applicable", "kind": None, "basis": None}


def funding_kind(opportunity):
    return funding_classification(opportunity)["kind"]


def _overlap_status(field):
    if field.get("status") == EvidenceStatus.CONFLICT:
        return "conflicting_evidence"
    if field.get("status") != EvidenceStatus.VERIFIED or not field.get("quote"):
        return "unknown"
    raw, quote = field["value"], field["quote"]
    # A notice may permit several applications yet pay for only one award.
    if re.search(r"중복\s*(?:지원|신청|선발)", quote) and not re.search(r"수혜|수령|지급", raw):
        return "unknown"
    award = r"(?:중복\s*(?:수혜|지급|수령)\s*)?"
    no_limit = r"제한(?:이|은)?\s*없(?:음|습니다|다)"
    if re.fullmatch(award + r"(?:가능|허용|" + no_limit + r")[.!]?", raw):
        return "explicitly_allowed"
    if re.fullmatch(r"없(?:음|습니다|다)[.!]?", raw) and re.search(
        r"중복\s*(?:수혜|지급|수령)\s*제한", quote
    ):
        return "explicitly_allowed"
    if re.search(no_limit, raw):
        return "unknown"  # Other clauses may restrict the scope of this exception.
    if re.search(r"불가|제외|제한|중복.{0,10}금지", raw):
        return "restricted"
    return "unknown"


def financial_view(opportunity) -> dict:
    """Separate verified figures, missing fields, and illustrative work ceilings."""
    fields = opportunity["evidence"]
    classification = funding_classification(opportunity)
    kind = classification["kind"]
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
    overlap_state = _overlap_status(fields.get("overlap_policy", {}))
    if resolved := split_award_evidence(opportunity):
        overlap_state, overlap = resolved
    purpose = observed(fields, "support_purpose")
    value = (purpose or {}).get("value", "")
    if "등록금" in value and "생활비" not in value:
        target = "tuition"
    elif "생활비" in value and "등록금" not in value:
        target = "living"
    else:
        target = "unknown"
    declared_period = observed(fields, "payment_cycle")
    amount_status = "parsed" if fixed_amount else "unknown"
    if fixed_amount and declared_period:
        other_period = _PAYMENT_PERIODS.get(declared_period["value"].strip())
        if fixed_amount["period"] is None:
            fixed_amount["period"] = other_period
        elif other_period is not None and fixed_amount["period"] != other_period:
            amount_status = "conflicting_payment_period"
            fixed_amount = None
    if fields.get("payment_cycle", {}).get("status") == EvidenceStatus.CONFLICT:
        fixed_amount, amount_status = None, "conflicting_payment_period"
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
        "classification": classification,
        "purpose": target,
        "amount": fixed_amount,
        "amount_status": amount_status,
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
        "support_period": [
            observed(fields, key) for key in ("support_starts_at", "support_ends_at")
        ],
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
