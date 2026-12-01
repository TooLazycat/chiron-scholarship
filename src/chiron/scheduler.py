from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise

from .core import KST, EvidenceStatus
from .matching import deadline_state


def _instant(text):
    if not isinstance(text, str) or len(text) > 40:
        raise ValueError("Use an ISO timestamp with its UTC offset")
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError("Use an ISO timestamp with its UTC offset")
    return value.astimezone(UTC)


def _preparation(deadline, status, request, clock):
    if not isinstance(request, dict) or request.keys() != {"tasks", "availability"}:
        raise ValueError("Provide ordered tasks and available time slots")
    tasks, slots = request["tasks"], request["availability"]
    if not isinstance(tasks, list) or not 1 <= len(tasks) <= 32:
        raise ValueError("Provide 1–32 tasks in the order they must be completed")
    if not isinstance(slots, list) or len(slots) > 64:
        raise ValueError("Provide up to 64 time slots")
    for task in tasks:
        if (
            not isinstance(task, dict)
            or task.keys() != {"name", "minutes", "basis"}
            or not isinstance(task["name"], str)
            or not 1 <= len(task["name"].strip()) <= 120
            or type(task["minutes"]) is not int
            or not 1 <= task["minutes"] <= 10080
            or task["basis"] not in ("confirmed", "estimate")
        ):
            raise ValueError("Each task needs a name, minutes, and confirmed or estimate basis")
    windows = []
    for slot in slots:
        if not isinstance(slot, dict) or slot.keys() != {"start", "end"}:
            raise ValueError("Each available time slot needs a start and end")
        start, end = _instant(slot["start"]), _instant(slot["end"])
        if end <= start:
            raise ValueError("The end must be later than the start")
        windows.append((start, end))
    windows.sort()
    if any(start < previous[1] for previous, (start, _) in pairwise(windows)):
        raise ValueError("Available time slots must not overlap")
    result = {"status": "deadline_unverified", "proposals": [], "unscheduled": tasks.copy()}
    if not deadline or status in {"closed", "expired"}:
        if status in {"closed", "expired"}:
            result["status"] = "closed"
        return result
    if deadline.get("precision") == "date":
        # Korean notices use KST. The start of that day is a conservative preparation target.
        boundary = datetime.combine(
            date.fromisoformat(deadline["value"]), time.min, KST
        ).astimezone(UTC)
        result["boundary_basis"] = "prepare_before_deadline_day_kst"
    elif deadline.get("precision") == "datetime":
        boundary = _instant(deadline["value"])
        result["boundary_basis"] = "verified_deadline"
    else:
        return result
    result["planning_boundary"] = boundary.isoformat()
    now = clock or datetime.now(UTC)
    pending, proposals = len(tasks), []
    for start, end in reversed(windows):
        start, end = max(start, now), min(end, boundary)
        while pending and start < end:
            task = tasks[pending - 1]
            planned_start = end - timedelta(minutes=task["minutes"])
            if planned_start < start:
                break
            proposals.append({**task, "start": planned_start.isoformat(), "end": end.isoformat()})
            end, pending = planned_start, pending - 1
    result.update(
        status="insufficient_time" if pending else "planned",
        proposals=[] if pending else list(reversed(proposals)),
        unscheduled=tasks.copy() if pending else [],
    )
    return result


def schedule(
    opportunity: dict, private_application: dict | None, *, clock=None, preparation=None
) -> dict:
    deadline = opportunity["evidence"].get("deadline_at")
    result = {
        "deadline_status": deadline_state(opportunity, clock),
        "official_deadline": deadline
        if deadline and deadline["status"] == EvidenceStatus.VERIFIED
        else None,
        "deadline_evidence": deadline,
        "confirmed_events": private_application["events"] if private_application else [],
    }
    if preparation is not None:
        result["preparation"] = _preparation(
            result["official_deadline"], result["deadline_status"], preparation, clock
        )
    return result
