"""명시적으로 승인한 로컬 stdio 세션에만 자격 및 준비 상태를 제공한다."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..eligibility_context import SENSITIVE_FIELDS
from ..qualifications import AWARD_STATUSES, KINDS

READ_TOOLS = {
    "list_qualification_records",
    "assess_opportunity_readiness",
    "find_opportunities_by_readiness",
}
WRITE_TOOLS = {"record_qualification", "update_opportunity_requirement"}
TOOLS = READ_TOOLS | WRITE_TOOLS


def visible(name, scope):
    if name in READ_TOOLS:
        return scope in {"read", "write", "owner"}
    if name in WRITE_TOOLS:
        return scope in {"write", "owner"}
    return True


def register(chiron, token, tool, read_only, local_write):
    from ..qualification_service import evaluate_opportunity_readiness
    from ..qualification_service import update_opportunity_requirement as change_requirement
    from ..readiness_recommendations import recommend_by_readiness

    @tool(local_write, local_only=True)
    def record_qualification(
        key: Annotated[str, Field(min_length=1, max_length=128)],
        kind: Annotated[
            str, Field(min_length=1, max_length=40, json_schema_extra={"enum": list(KINDS)})
        ],
        name: Annotated[str, Field(min_length=1, max_length=120)],
        expected_version: Annotated[int, Field(ge=0, strict=True)],
        confirmed: Annotated[bool, Field(strict=True)],
        details: Annotated[
            dict[str, Any],
            Field(
                description=(
                    "종류별 확인값만 사용합니다. scholarship.award_status: "
                    + ", ".join(AWARD_STATUSES)
                )
            ),
        ]
        | None = None,
        status: Literal["confirmed", "absent", "unknown", "withdrawn"] = "confirmed",
        valid_from: Annotated[str, Field(max_length=10)] | None = None,
        valid_until: Annotated[str, Field(max_length=10)] | None = None,
        evidence_ref: Annotated[str, Field(max_length=250)] | None = None,
        evidence_fact: Annotated[
            dict[str, Any],
            Field(
                description="소유자가 승인한 포트폴리오 사실에 연결할 때만 id와 version을 지정합니다.",
                json_schema_extra={
                    "properties": {
                        "id": {"type": "string"},
                        "version": {"type": "integer", "minimum": 1},
                    },
                    "required": ["id", "version"],
                    "additionalProperties": False,
                },
            ),
        ]
        | None = None,
        consent_fields: Annotated[list[str], Field(max_length=2)] | None = None,
    ) -> dict[str, Any]:
        """직무교육, 장학금, 자격증 등 사용자가 확인한 이력을 기록합니다. 직무교육 등록에는 과정명만 물으면 됩니다.
        첫 등록은 expected_version=0, 수정과 철회는 조회한 버전을 사용합니다. 사용자가 말한 값만 기록하세요.
        training은 name에 과정명을 사용합니다. 교육기관, 이수일, 시간, 수료증은 사용자가 제공한 경우에만
        details의 provider, completion_date(YYYY-MM-DD), hours, certificate에 기록합니다.
        scholarship은 name에 장학금명, details에 term(YYYY-1 또는 YYYY-2), award_status, 확인된 category,
        amount, restrictions를 넣습니다. 신청, 선발, 실제 수령을 구분합니다. 빈 이력을 미수혜로 처리하지 마세요.
        민감한 선언은 해당 사실에 별도 동의를 받은 소유자만 처리합니다."""
        data = {"kind": kind, "name": name, "status": status, "details": details or {}}
        for field, value in (
            ("valid_from", valid_from),
            ("valid_until", valid_until),
            ("evidence_ref", evidence_ref),
            ("evidence_fact", evidence_fact),
        ):
            if value is not None:
                data[field] = value
        row = chiron.memory.put_qualification_record(
            token,
            key,
            data,
            expected_version=expected_version,
            confirmed=confirmed,
            consent_fields=consent_fields or (),
        )
        return {field: row[field] for field in ("id", "version", "kind", "status") if field in row}

    @tool(read_only, local_only=True)
    def list_qualification_records(
        kind: Annotated[str, Field(max_length=40)] | None = None,
        offset: Annotated[int, Field(ge=0, strict=True)] = 0,
        limit: Annotated[int, Field(ge=1, le=100, strict=True)] = 20,
    ) -> dict[str, Any]:
        """내 자격 이력을 확인합니다. 국적과 장애 여부는 응답에서 제외합니다. 수정 전 id와 버전을 확인하세요."""
        rows = [
            row
            for row in chiron.memory.qualification_records(token)["records"]
            if not (row["kind"] == "declaration" and row["name"] in SENSITIVE_FIELDS)
            and (kind is None or row["kind"] == kind)
        ]
        page = rows[offset : offset + limit]
        return {
            "records": page,
            "total": len(rows),
            "next_offset": offset + limit if offset + limit < len(rows) else None,
        }

    @tool(read_only, local_only=True)
    def assess_opportunity_readiness(
        opportunity_id: Annotated[str, Field(min_length=1, max_length=128)],
        application_id: Annotated[str, Field(min_length=1, max_length=96)] | None = None,
        preparation: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """이 공고에 지원하려면 무엇이 더 필요한지 공식 근거와 함께 확인합니다.
        충족한 자격, 준비할 조건, 추가 확인할 사실과 각 단계의 준비 행동을 구분하세요.
        공고 ID가 없으면 find_opportunities_by_readiness로 먼저 찾습니다.
        준비 일정을 계산하려면 preparation의 minutes_by_requirement에 항목 ID별 예상 소요시간(분),
        availability에 사용자가 확인한 start와 end(시간대 포함) 목록을 지정합니다."""
        return evaluate_opportunity_readiness(
            chiron, token, opportunity_id, application_id=application_id, preparation=preparation
        )

    @tool(read_only, local_only=True)
    def find_opportunities_by_readiness(
        query: Annotated[str, Field(max_length=200)] | None = None,
        category: Annotated[str, Field(max_length=100)] | None = None,
        group: Literal[
            "ELIGIBLE", "CONDITIONAL", "NEEDS_VERIFICATION", "INELIGIBLE", "CONFLICTING_EVIDENCE"
        ]
        | None = None,
        limit: Annotated[int, Field(ge=1, le=100, strict=True)] = 20,
        compare_funding_ids: Annotated[
            list[Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]],
            Field(min_length=2, max_length=5),
        ]
        | None = None,
        published_window_only: Annotated[bool, Field(strict=True)] = False,
    ) -> dict[str, Any]:
        """현재 자격과 준비할 조건을 기준으로 공고를 찾습니다. 장학금은 category=scholarship,
        지금 접수 가능한 공고는 group=ELIGIBLE, published_window_only=true를 함께 사용하세요.
        구체적인 남은 자격 조건이 있는 공고는 group=CONDITIONAL을 사용하세요.
        각 공고의 접수 가능 여부와 날짜를 따로 확인하고, 추천 순위나 조건부 가능을 수혜 확정으로 설명하지 마세요.
        사용자가 지원금 조합 비교를 요청한 경우에만 compare_funding_ids에 직접 비교할 공고 ID 2~5개를 지정하세요.
        portfolios에 동시 신청, 선정 시 중복 수혜, 시간 충돌과 기존 수혜 조건의 재확인 여부가 표시됩니다."""
        result = recommend_by_readiness(
            chiron,
            token,
            category=category,
            query=query,
            group=group,
            limit=limit,
            published_window_only=published_window_only,
        )
        if compare_funding_ids is not None:
            comparison = chiron.scholarships(
                token, compare_ids=compare_funding_ids, use_qualification_records=True
            )
            result["portfolios"] = comparison["portfolios"]
        return result

    @tool(local_write, local_only=True)
    def update_opportunity_requirement(
        opportunity_id: Annotated[str, Field(min_length=1, max_length=128)],
        requirement_id: Annotated[str, Field(min_length=1, max_length=128)],
        expected_source_revision: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")],
        expected_version: Annotated[int, Field(ge=0, strict=True)],
        state: Literal[
            "not_started",
            "in_progress",
            "user_confirmed",
            "evidence_verified",
            "rejected",
            "expired",
            "requires_reverification",
        ],
        confirmed: Annotated[bool, Field(strict=True)],
        evidence_fact_id: Annotated[str, Field(min_length=1, max_length=128)] | None = None,
        evidence_fact_version: Annotated[int, Field(ge=1, strict=True)] | None = None,
        application_id: Annotated[str, Field(min_length=1, max_length=96)] | None = None,
        valid_until: Annotated[str, Field(max_length=10)] | None = None,
    ) -> dict[str, Any]:
        """학과 추천, 서류 준비 등 사용자가 확인한 진행 상황을 해당 공고에만 저장하고 다시 판정합니다.
        assess_opportunity_readiness의 source_revision과 추적 가능한 항목의 id, tracking_version을 사용하세요.
        사용자 진술은 user_confirmed, 원본 증빙이 필요한 경우 해당 사실과 버전을 제시하세요."""
        return change_requirement(
            chiron,
            token,
            opportunity_id,
            requirement_id,
            state,
            expected_source_revision=expected_source_revision,
            expected_version=expected_version,
            confirmed=confirmed,
            evidence_fact_id=evidence_fact_id,
            evidence_fact_version=evidence_fact_version,
            application_id=application_id,
            valid_until=valid_until,
        )
