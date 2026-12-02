"""Compare explicitly published attendance intervals in a selected local shortlist."""

import re
from datetime import UTC, datetime
from itertools import combinations

from .core import KST

_DATE = r"\d{4}[-.]\d{1,2}[-.]\d{1,2}"
_TIME = r"\d{1,2}:\d{2}"
_FIXED = re.compile(
    rf"(?P<event>면접|근무|실습|활동)\s*일시\s*[:：]\s*"
    rf"(?P<day>{_DATE})\s+(?P<start>{_TIME})\s*[~～∼–—]\s*"
    rf"(?:(?P<end_day>{_DATE})\s+)?(?P<end>{_TIME})"
)


def _instant(day, clock):
    year, month, date = map(int, re.split(r"[.-]", day))
    hour, minute = map(int, clock.split(":"))
    return datetime(year, month, date, hour, minute, tzinfo=KST)


def _interval(role, fields, same_document):
    start = fields.get(role + "_starts_at", {})
    end = fields.get(role + "_ends_at", {})
    statement = fields.get(role + "_statement", {})
    if not all(same_document(field) for field in (start, end, statement)):
        return None
    if (
        start.get("precision") != "datetime"
        or end.get("precision") != "datetime"
        or start["locator"] != end["locator"]
        or start["locator"] != statement["locator"]
        or start["quote"] != end["quote"]
        or start["quote"] != statement["quote"]
        or statement.get("value") != statement["quote"]
    ):
        return None
    match = _FIXED.fullmatch(statement["quote"].strip())
    if not match or (match["event"] == "면접") != (role == "interview"):
        return None
    try:
        beginning = _instant(match["day"], match["start"])
        finish = _instant(match["end_day"] or match["day"], match["end"])
        if (
            beginning.date() != finish.date()
            or finish <= beginning
            or datetime.fromisoformat(start["value"]) != beginning
            or datetime.fromisoformat(end["value"]) != finish
        ):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return {
        "role": role,
        "start": beginning.astimezone(UTC).isoformat(),
        "end": finish.astimezone(UTC).isoformat(),
        "evidence": statement,
    }


def attendance_terms(fields, same_document):
    intervals, unknown = [], []
    for role in ("interview", "activity"):
        names = (role + "_statement", role + "_at", role + "_starts_at", role + "_ends_at")
        if any(k.startswith("application_scope_") and k.endswith(names) for k in fields):
            unknown.append(role + "_scope")
            continue
        if any(k in fields for k in names):
            if item := _interval(role, fields, same_document):
                intervals.append(item)
            else:
                unknown.append(role)
    if not intervals and not unknown:
        unknown.append("no_published_interval")
    return {"intervals": intervals, "unresolved": unknown}


def compare_attendance(members):
    conflicts = []
    slots = [
        (item["id"], interval) for item in members for interval in item["attendance"]["intervals"]
    ]
    for (first, a), (second, b) in combinations(slots, 2):
        start, end = max(a["start"], b["start"]), min(a["end"], b["end"])
        if start < end:
            conflicts.append(
                {
                    "first_id": first,
                    "first_role": a["role"],
                    "second_id": second,
                    "second_role": b["role"],
                    "overlap_start": start,
                    "overlap_end": end,
                }
            )
    missing = [item["id"] for item in members if item["attendance"]["unresolved"]]
    status = "no_overlap_in_published_intervals"
    if conflicts:
        status = "overlap"
    elif missing:
        status = "needs_verification"
    return {"status": status, "conflicts": conflicts, "unresolved_ids": missing}
