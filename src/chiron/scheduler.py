from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise

from .core import KST, EvidenceStatus
from .matching import deadline_state
from .notice_semantics import review_application_dates


def _instant(text):
    if not isinstance(text, str) or len(text) > 40:
        raise ValueError("Use an ISO timestamp with its UTC offset")
    value = datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError("Use an ISO timestamp with its UTC offset")
    return value.astimezone(UTC)


def _planning_boundary(deadline):
    if not deadline:
        return None
    if deadline.get("precision") == "date":
        return datetime.combine(date.fromisoformat(deadline["value"]), time.min, KST).astimezone(
            UTC
        )
    if deadline.get("precision") == "datetime":
        return _instant(deadline["value"])
    return None


def _preparation(deadline, status, request, clock, task_bounds=None):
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
    if status in {"closed", "expired"}:
        result["status"] = "closed"
        return result
    boundary = _planning_boundary(deadline)
    if boundary is None:
        if not task_bounds or not all(task_bounds):
            return result
        boundary = max(task_bounds)
        result["boundary_basis"] = "verified_task_deadlines"
    else:
        result["boundary_basis"] = (
            "prepare_before_deadline_day_kst"
            if deadline["precision"] == "date"
            else "verified_deadline"
        )
    result["planning_boundary"] = boundary.isoformat()
    now = clock or datetime.now(UTC)
    pending, proposals = len(tasks), []
    for start, end in reversed(windows):
        start, end = max(start, now), min(end, boundary)
        while pending and start < end:
            task = tasks[pending - 1]
            if task_bounds and task_bounds[pending - 1] is not None:
                end = min(end, task_bounds[pending - 1])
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


def _requirement_schedule(plan, readiness, request, clock):
    pending = [
        row
        for row in readiness["requirements"]
        if row["stage"] in {"eligibility", "application"}
        and row["status"] != "met"
        and row["action"]
        and row["mandatory"] is not False
    ]
    plan["requirements"] = [
        {key: row[key] for key in ("id", "description", "stage", "mandatory", "action", "deadline")}
        for row in pending
    ]
    if request is None:
        return
    if not isinstance(request, dict) or request.keys() != {
        "minutes_by_requirement",
        "availability",
    }:
        raise ValueError("준비 항목별 예상 소요 시간과 가능한 시간대를 입력하세요.")
    estimates = request["minutes_by_requirement"]
    if not isinstance(estimates, dict) or not estimates or len(estimates) > 32:
        raise ValueError("현재 공고의 준비 항목을 1~32개 선택하세요.")
    by_id = {row["id"]: row for row in pending}
    if estimates.keys() - by_id.keys():
        raise ValueError("이미 완료됐거나 현재 공고에 없는 준비 항목입니다.")
    tasks = [
        {"name": by_id[key]["description"][:120], "minutes": minutes, "basis": "estimate"}
        for key, minutes in estimates.items()
    ]
    # 공고 마감은 시간 배정에만 쓰고 추천서 발급 마감으로 표시하지 않는다.
    boundary = plan["official_deadline"] if readiness["application_deadline"] else None
    allocation = _preparation(
        boundary,
        plan["deadline_status"],
        {"tasks": tasks, "availability": request["availability"]},
        clock,
        task_bounds=[
            _planning_boundary(
                {
                    "value": by_id[key]["deadline"],
                    "precision": "date" if len(by_id[key]["deadline"]) == 10 else "datetime",
                }
            )
            if by_id[key]["deadline"]
            else None
            for key in estimates
        ],
    )
    for key, row in zip(
        estimates, allocation["proposals"] or allocation["unscheduled"], strict=True
    ):
        row["requirement_id"] = key
    plan["preparation"] = allocation


def schedule(
    opportunity: dict,
    private_application: dict | None,
    *,
    clock=None,
    preparation=None,
    readiness=None,
    requirement_preparation=None,
) -> dict:
    deadline = review_application_dates(opportunity["evidence"]).get("deadline_at")
    result = {
        "deadline_status": deadline_state(opportunity, clock),
        "official_deadline": deadline
        if deadline and deadline["status"] == EvidenceStatus.VERIFIED
        else None,
        "deadline_evidence": deadline,
        "confirmed_events": private_application["events"] if private_application else [],
    }
    if requirement_preparation is not None and (readiness is None or preparation is not None):
        raise ValueError("현재 준비 요건을 조회한 뒤 한 가지 방식으로 일정을 요청하세요.")
    if readiness is not None:
        if readiness["opportunity_id"] != opportunity["id"]:
            raise ValueError("일정과 자격 판정의 공고가 다릅니다.")
        _requirement_schedule(result, readiness, requirement_preparation, clock)
    if preparation is not None:
        result["preparation"] = _preparation(
            result["official_deadline"], result["deadline_status"], preparation, clock
        )
    return result
