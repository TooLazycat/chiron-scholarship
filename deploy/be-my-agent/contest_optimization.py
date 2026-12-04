"""Read-only contest examples of the CHIRON 0.3.3 planning engines."""

from datetime import date, datetime
from pathlib import Path

from contest_intelligence import synthetic_profile

from chiron.applications import draft, verify_draft, writing_context
from chiron.core import KST, ChironError, Question
from chiron.scheduler import schedule
from chiron.scholarship import compare_support
from chiron.scholarship_demo import CLOCK, SOURCE
from chiron.service import Chiron

_FIXTURES = {
    "0bcf4a8dd11b8845b48fb037f33b1f0a": ("work", "[합성] 교내 근로장학생"),
    "273d48cd988bff54ba64873e0afa7605": ("excluded", "[합성] 학년 제한 장학금"),
    "5c50355ed021b493ee3a643905d34148": ("living", "[합성] 생활비 지원사업"),
    "f1da1971fb614ab90a3864e9aefd3dcc": ("missing", "[합성] 외부 동문 장학금"),
}
_LIVING_ID = "5c50355ed021b493ee3a643905d34148"
_PROFILES = ("third_year", "first_year", "missing_academics")
_SLOTS = {
    "enough_time": {"start": "2026-12-09T18:00:00+09:00", "end": "2026-12-09T20:00:00+09:00"},
    "short_window": {"start": "2026-12-09T18:00:00+09:00", "end": "2026-12-09T18:15:00+09:00"},
}
_TASKS = (
    {"name": "collect_documents", "minutes": 30, "basis": "estimate"},
    {"name": "draft_study_plan", "minutes": 45, "basis": "estimate"},
    {"name": "check_submission", "minutes": 15, "basis": "estimate"},
)
_EXPERIENCES = (
    {
        "id": "demo-campus-studies",
        "title": "학업 계획 활동",
        "role": "자료 정리 담당",
        "task": "활동별 학업 목표를 정리",
        "action": "실습 기록을 분류하고 학업 계획에 반영",
        "individual_result": "학업 계획 초안과 실습 기록 목록 작성",
        "tags": ["학업", "계획", "활동"],
        "status": "user_confirmed",
        "version": 1,
    },
)
_READ_ONLY = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
OPTIMIZATION_TOOLS = [
    {
        "name": "compare_funding",
        "description": "합성 공고의 지원 조합, 지급 예정일, 중복 신청 및 수혜 조건을 비교합니다.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["opportunity_ids"],
            "properties": {
                "profile_id": {"type": "string", "enum": list(_PROFILES), "default": "third_year"},
                "opportunity_ids": {
                    "type": "array",
                    "minItems": 2,
                    "maxItems": 4,
                    "uniqueItems": True,
                    "items": {"type": "string", "enum": list(_FIXTURES)},
                },
            },
        },
        "annotations": _READ_ONLY,
    },
    {
        "name": "prepare_application",
        "description": "합성 생활비 지원사업의 문항 한도, 경험 근거와 초안 검증 요약을 확인하고 준비 일정을 계산합니다.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["opportunity_id"],
            "properties": {
                "opportunity_id": {"type": "string", "enum": [_LIVING_ID]},
                "availability_id": {
                    "type": "string",
                    "enum": list(_SLOTS),
                    "default": "enough_time",
                },
            },
        },
        "annotations": _READ_ONLY,
    },
]


def _opportunity(chiron, key):
    """Keep synthetic records apart from all publisher or personal records."""
    slug, title = _FIXTURES[key]
    url = f"{SOURCE.listing_url}/{slug}"
    stored = chiron.public.get(key)
    if (
        stored["id"] != key
        or stored["title"] != title
        or stored["official_url"] != url
        or set(stored["source_ids"]) != {SOURCE.id}
        or stored["freshness"]["data_origin"] != "synthetic_example"
    ):
        raise ValueError("Synthetic fixture unavailable")
    return stored


def _kst(value):
    if value is None:
        return None
    if len(value) == 10:
        return date.fromisoformat(value).isoformat()
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None:
        raise ValueError("Missing time-zone offset")
    return instant.astimezone(KST).isoformat()


def _observed_date(evidence):
    if not evidence or evidence["status"] != "VERIFIED":
        return None
    return _kst(evidence["value"])


def _number_range(item):
    if not item:
        return None
    return {name: item[name] for name in ("currency", "min", "max", "period")}


def _member(member, assessment, notice):
    finance = assessment["financial"]
    estimate = finance["earnings_estimate"]
    return {
        "id": member["id"],
        "title": _FIXTURES[member["id"]][1],
        "source_url": notice["official_url"],
        "kind": member["kind"],
        "demo_eligibility": member["eligibility"],
        "application_window": member["window"],
        "application_deadline_kst": _observed_date(member["published_terms"].get("deadline_at")),
        "joint_application_rule": member["applications"]["rule"],
        "joint_award_rule": member["awards"]["rule"],
        "published_award_range": _number_range(finance["amount"]),
        "one_off_amount_krw": member["one_off_amount_krw"],
        "published_payment_date": _observed_date(finance["payment"]),
        "fixed_payment_date": member["fixed_payment_day"],
        "hourly_wage": _number_range(finance["hourly_wage"]),
        "work_earnings_estimate": (
            {
                name: estimate[name]
                for name in (
                    "assumed_hours",
                    "gross_ceiling_krw_if_all_hours_worked",
                    "guaranteed",
                    "period",
                )
            }
            if estimate
            else None
        ),
    }


def _funding(chiron, keys, profile_id):
    if (
        not isinstance(keys, list)
        or not 2 <= len(keys) <= 4
        or not all(isinstance(key, str) and key in _FIXTURES for key in keys)
        or len(set(keys)) != len(keys)
        or profile_id not in _PROFILES
    ):
        return None
    notices = {key: _opportunity(chiron, key) for key in keys}
    report = compare_support(
        notices.values(),
        synthetic_profile(profile_id),
        clock=CLOCK,
        compare_ids=keys,
    )
    assessments = {
        item["id"]: item
        for group in ("eligible", "needs_verification", "excluded")
        for item in report[group]
    }
    portfolio = report["portfolios"]
    return {
        "data_origin": "synthetic_example",
        "profile_id": profile_id,
        "scenario_clock_kst": _kst(report["checked_at"]),
        "members": [
            _member(member, assessments[member["id"]], notices[member["id"]])
            for member in portfolio["members"]
        ],
        "combinations": [
            {
                "ids": row["ids"],
                "joint_applications": row["simultaneous_applications"],
                "joint_awards_if_selected": row["simultaneous_awards_if_selected"],
                "attendance": row["attendance"]["status"],
                "joint_one_off_amount_krw_if_awarded": row[
                    "stated_one_off_total_krw_if_all_awarded"
                ],
            }
            for row in portfolio["combinations"]
        ],
        "conditional_living_award_maxima": portfolio["conditional_living_award_maxima"],
        "guaranteed_payout_krw": None,
    }


def _prepare(chiron, key, availability):
    if key != _LIVING_ID or availability not in _SLOTS:
        return None
    notice = _opportunity(chiron, key)
    questions = [q for q in notice["questions"] if q["id"] == "study" and q["basis"] == "fixture"]
    if len(questions) != 1:
        return None
    question = Question(**questions[0])
    context = writing_context(notice, question, _EXPERIENCES)
    demonstration = draft(notice, question, _EXPERIENCES)
    verified = verify_draft(
        demonstration, {experience["id"]: experience for experience in _EXPERIENCES}
    )
    timing = schedule(
        notice,
        None,
        clock=CLOCK,
        preparation={"tasks": list(_TASKS), "availability": [_SLOTS[availability]]},
    )
    preparation = timing["preparation"]
    return {
        "data_origin": "synthetic_example",
        "opportunity_id": key,
        "title": _FIXTURES[key][1],
        "source_url": notice["official_url"],
        "question": {"id": question.id, "limit": question.limit, "unit": question.unit},
        "question_focus": context["question_focus"],
        "experience_facts": [
            {"id": fact["fact_id"], "field": fact["field"], "ownership": fact["ownership"]}
            for fact in context["facts"]
        ],
        "draft_validation": {
            "state": demonstration["state"],
            "character_count": demonstration["length"],
            "evidence_ids": [claim["fact_id"] for claim in demonstration["claims"]],
            "facts_verified": verified,
            "saved": False,
        },
        "deadline_kst": _observed_date(timing["official_deadline"]),
        "schedule_status": preparation["status"],
        "schedule": [
            {
                "task": row["name"],
                "estimated_minutes": row["minutes"],
                "start_kst": _kst(row["start"]),
                "end_kst": _kst(row["end"]),
            }
            for row in preparation["proposals"]
        ],
        "unscheduled_tasks": [row["name"] for row in preparation["unscheduled"]],
    }


def run_optimization(data_dir: Path, name: str, arguments: dict) -> dict | None:
    """Run an existing core calculation on the frozen public synthetic fixture."""
    if not isinstance(arguments, dict):
        return None
    chiron = Chiron(data_dir, public_read_only=True)
    try:
        if name == "compare_funding" and not arguments.keys() - {"opportunity_ids", "profile_id"}:
            return _funding(
                chiron,
                arguments.get("opportunity_ids"),
                arguments.get("profile_id", "third_year"),
            )
        if name == "prepare_application" and not arguments.keys() - {
            "opportunity_id",
            "availability_id",
        }:
            return _prepare(
                chiron,
                arguments.get("opportunity_id"),
                arguments.get("availability_id", "enough_time"),
            )
    except (ChironError, KeyError, TypeError, ValueError):
        return None
    return None
