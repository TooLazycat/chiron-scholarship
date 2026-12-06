"""로컬 자격 기록과 공고별 준비 상태를 한 시점의 판정으로 연결한다."""

from datetime import date, datetime, time

from .core import KST, ChironError
from .qualification_access import principal
from .qualifications import known_at
from .readiness import assess_readiness, source_revision
from .requirement_tracking import TrackingStore


def assessment_clock(as_of=None):
    if as_of is None:
        return datetime.now(KST)
    if isinstance(as_of, datetime):
        if as_of.utcoffset() is None:
            raise ValueError("판정 시각에는 시간대가 필요합니다.")
        return as_of.astimezone(KST)
    day = as_of if isinstance(as_of, date) else date.fromisoformat(as_of)
    return datetime.combine(day, time.min, KST)


def readiness_in_transaction(
    memory,
    conn,
    owner,
    opportunity,
    *,
    application_id=None,
    as_of=None,
    include_sensitive=False,
    profile=None,
):
    """인증된 호출자가 확보한 비공개 읽기 트랜잭션을 그대로 사용한다."""
    clock = assessment_clock(as_of)
    day = clock.date().isoformat()
    if profile is None:
        profile = memory._owner_decision_profile(
            conn, owner, include_sensitive=include_sensitive, as_of=clock
        )
    revision = source_revision(opportunity)
    tracker = TrackingStore(memory)
    progress = tracker.current_for_owner(
        conn, owner, opportunity["id"], revision, application_id=application_id, as_of=day
    )
    result = assess_readiness(opportunity, profile, progress, clock=clock)
    for requirement in result["requirements"]:
        if requirement["trackable"]:
            current = progress.get(requirement["id"], {})
            requirement["tracking_version"] = (
                current["version"] if known_at(current.get("updated_at"), clock) else 0
            )
    return result


def evaluate_opportunity_readiness(
    chiron,
    token,
    opportunity_id,
    *,
    application_id=None,
    as_of=None,
    include_sensitive=False,
    preparation=None,
):
    from .scheduler import schedule
    from .scholarship import application_window

    clock = assessment_clock(as_of)
    with chiron.memory.db.transaction() as conn:
        owner = principal(conn, token, sensitive=include_sensitive)
        opportunity = chiron.public.get(opportunity_id)
        result = readiness_in_transaction(
            chiron.memory,
            conn,
            owner,
            opportunity,
            application_id=application_id,
            as_of=clock,
            include_sensitive=include_sensitive,
        )
    result["application_window"] = application_window(opportunity, clock)
    result["schedule"] = schedule(
        opportunity, None, clock=clock, readiness=result, requirement_preparation=preparation
    )
    return result


def update_opportunity_requirement(
    chiron,
    token,
    opportunity_id,
    requirement_id,
    state,
    *,
    expected_source_revision,
    expected_version,
    confirmed=False,
    evidence_fact_id=None,
    evidence_fact_version=None,
    application_id=None,
    valid_until=None,
):
    with chiron.memory.db.transaction() as conn:
        owner = principal(conn, token, write=True)
        opportunity = chiron.public.get(opportunity_id)
        if source_revision(opportunity) != expected_source_revision:
            raise ChironError(
                "SOURCE_CHANGED", "공고가 바뀌었습니다. 자격과 준비 항목을 다시 확인하세요."
            )
        view = readiness_in_transaction(
            chiron.memory, conn, owner, opportunity, application_id=application_id
        )
    requirement = next(
        (r for r in view["requirements"] if r["id"] == requirement_id and r["trackable"]),
        None,
    )
    if requirement is None:
        raise ChironError(
            "REQUIREMENT_UNKNOWN", "현재 공고에서 추적할 수 있는 준비 항목을 선택하세요."
        )
    stored = TrackingStore(chiron.memory).put(
        token,
        opportunity_id,
        view["source_revision"],
        requirement_id,
        state,
        expected_version=expected_version,
        confirmed=confirmed,
        evidence_fact_id=evidence_fact_id,
        evidence_fact_version=evidence_fact_version,
        application_id=application_id,
        valid_until=valid_until,
        requirement=requirement,
        official_url=opportunity["official_url"],
    )
    # A notice may have been corrected during the write. Return a fresh read of both databases.
    assessment = evaluate_opportunity_readiness(
        chiron, token, opportunity_id, application_id=application_id
    )
    return {"record": stored, "assessment": assessment}
