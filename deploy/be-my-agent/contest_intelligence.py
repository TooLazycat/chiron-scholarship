"""Expose the released CHIRON rule and ranking engines for fixed synthetic profiles."""

import re
from copy import deepcopy
from pathlib import Path

from contest_output import opportunity

from chiron.core import ChironError
from chiron.matching import eligibility, recommend
from chiron.scholarship_demo import CLOCK, FINANCIAL, PROFILE, SOURCE
from chiron.service import Chiron

SYNTHETIC_SCENARIOS = {
    "third_year": {
        **PROFILE,
        "financial_context": FINANCIAL,
        "preferred_categories": ["financial_support", "student_work"],
    },
    "first_year": {
        **PROFILE,
        "year": 1,
        "financial_context": FINANCIAL,
        "preferred_categories": ["scholarship"],
    },
    "missing_academics": {
        **PROFILE,
        "financial_context": {
            key: value for key, value in FINANCIAL.items() if key not in {"gpa", "credits"}
        },
        "preferred_categories": ["financial_support", "student_work"],
    },
}
PROFILE_SCHEMA = {
    "type": "string",
    "enum": list(SYNTHETIC_SCENARIOS),
    "description": "third_year는 3학년, first_year는 1학년, missing_academics는 성적과 이수학점이 없는 합성 사례입니다.",
}
TOOL_ANNOTATIONS = {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False}
INTELLIGENCE_TOOLS = (
    {
        "name": "evaluate_eligibility",
        "description": "합성 공고와 합성 프로필의 자격 조건을 비교합니다. 공식 공고에는 확인 범위와 원문만 표시합니다.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["profile_id", "opportunity_id"],
            "properties": {
                "profile_id": PROFILE_SCHEMA,
                "opportunity_id": {"type": "string", "pattern": "^[0-9a-f]{32}$"},
            },
        },
        "annotations": TOOL_ANNOTATIONS,
    },
    {
        "name": "recommend_opportunities",
        "description": "선택한 합성 프로필을 기준으로 합성 공고를 자격과 선호도에 따라 정렬합니다.",
        "inputSchema": {
            "type": "object",
            "additionalProperties": False,
            "required": ["profile_id"],
            "properties": {
                "profile_id": PROFILE_SCHEMA,
                "limit": {"type": "integer", "minimum": 1, "maximum": 5, "default": 5},
            },
        },
        "annotations": TOOL_ANNOTATIONS,
    },
)
DECISIONS = {"ELIGIBLE", "INELIGIBLE", "NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"}
CHECK_STATES = {"met", "unmet", "unknown"}
CONDITION_KINDS = {"enrollment", "year_in", "gpa", "credits", "aid_bracket", "multichild"}
RANK_COMPONENTS = ("matched_terms", "preferred_categories", "confirmed_experiences", "career_goals")
AVAILABILITY = {
    "upcoming",
    "not_open_yet",
    "deadline_time_unknown",
    "capacity_unconfirmed",
    "rolling_unconfirmed",
    "unknown",
}


def synthetic_profile(profile_id):
    if not isinstance(profile_id, str) or profile_id not in SYNTHETIC_SCENARIOS:
        return None
    return deepcopy(SYNTHETIC_SCENARIOS[profile_id])


def _predicate(item):
    kind = item.get("kind")
    value = item.get("value")
    if kind not in CONDITION_KINDS:
        return None
    if kind == "enrollment" and value != "enrolled":
        return None
    if kind == "year_in" and (
        not isinstance(value, list)
        or not 1 <= len(value) <= 9
        or any(type(year) is not int or not 1 <= year <= 9 for year in value)
    ):
        return None
    if kind in {"credits", "aid_bracket"} and (type(value) is not int or not 0 <= value <= 50):
        return None
    if kind == "gpa" and (
        not isinstance(value, str) or not re.fullmatch(r"[0-5]\.[0-9]{1,2}", value, re.ASCII)
    ):
        return None
    if kind == "multichild" and type(value) is not bool:
        return None
    result = {"kind": kind, "value": value}
    for field, options in (
        ("op", ("gte", "lte")),
        ("period", ("previous_term",)),
        ("scale", ("4.5",)),
        ("term", ("2027-1",)),
    ):
        if item.get(field) in options:
            result[field] = item[field]
    return result


def _rule(item, depth=0):
    if not isinstance(item, dict) or depth > 8:
        return None
    operator = item.get("operator")
    if operator in ("all", "any", "not"):
        children = item.get("conditions")
        if not isinstance(children, list) or not 1 <= len(children) <= 8:
            return None
        if operator == "not" and len(children) != 1:
            return None
        projected = [_rule(child, depth + 1) for child in children]
        return {"operator": operator, "conditions": projected} if all(projected) else None
    return _predicate(item)


def _status(value):
    return value if value in CHECK_STATES else "unknown"


def _check(item):
    predicate = _predicate(item)
    path = item.get("path")
    if (
        predicate is None
        or not isinstance(path, str)
        or not re.fullmatch(r"required(?:\.conditions\[[0-9]\]){0,8}", path, re.ASCII)
    ):
        return None
    return {
        **predicate,
        "path": path,
        "status": _status(item.get("status")),
        "under_negation": item.get("under_negation") is True,
        "may_resolve_decision": item.get("may_resolve_decision") is True,
    }


def _decision(result):
    decision = result.get("decision")
    candidate = result.get("candidate_status")
    return {
        "decision": decision if decision in DECISIONS else "NEEDS_VERIFICATION",
        "candidate_status": (
            candidate if candidate in DECISIONS | {"POTENTIALLY_ELIGIBLE"} else "NEEDS_VERIFICATION"
        ),
        "criteria_result": _status(result.get("confirmed_requirements")),
        "criteria_complete": result.get("requirements_complete") is True,
        "condition_tree": _rule(result.get("rule")),
        "checks": [out for item in result.get("checks", []) if (out := _check(item)) is not None],
    }


def _is_synthetic(item):
    return (
        item.get("source_ids") == [SOURCE.id]
        and item.get("freshness", {}).get("data_origin") == "synthetic_example"
    )


def _evaluate(chiron, opportunity_id, profile_id, profile):
    if not isinstance(opportunity_id, str) or not re.fullmatch(r"[0-9a-f]{32}", opportunity_id):
        return None
    try:
        item = chiron.public.get(opportunity_id)
    except ChironError as exc:
        if exc.code != "NOT_FOUND":
            raise
        return None
    notice = opportunity(item)
    if notice is None:
        return None
    if notice["data_origin"] == "publisher_snapshot":
        return {
            "scope": "official_snapshot_only",
            "notice": notice,
            "decision": "NEEDS_VERIFICATION",
            "reason_code": "OFFICIAL_REQUIREMENTS_PARTIAL",
        }
    if not _is_synthetic(item):
        return None
    return {
        "scope": "synthetic_demo",
        "profile_id": profile_id,
        "notice": notice,
        **_decision(eligibility(item, profile)),
    }


def _recommend(chiron, profile_id, profile, limit):
    if type(limit) is not int or not 1 <= limit <= 5:
        return None
    found = chiron.public.search(source_id=SOURCE.id, limit=5, include_coverage=False)
    pool = [
        item for item in found["items"] if _is_synthetic(item) and opportunity(item) is not None
    ]
    results = recommend(pool, profile, [], clock=CLOCK, limit=limit)
    return {
        "scope": "synthetic_demo",
        "profile_id": profile_id,
        "simulation_at": CLOCK.isoformat(),
        "opportunities_considered": len(pool),
        "eligible": [
            row["opportunity"]["id"]
            for row in results
            if row["eligibility"]["decision"] == "ELIGIBLE"
        ],
        "needs_verification": [
            row["opportunity"]["id"]
            for row in results
            if row["eligibility"]["status"] == "needs_review"
        ],
        "items": [
            {
                "notice": opportunity(row["opportunity"]),
                "eligibility": _decision(row["eligibility"]),
                "availability": row["availability"]
                if row["availability"] in AVAILABILITY
                else "unknown",
                "relevance_score": row["relevance_score"],
                "relevance_components": {
                    name: row["relevance_components"][name] for name in RANK_COMPONENTS
                },
            }
            for row in results
        ],
    }


def run_intelligence(data_dir: Path, name: str, arguments: dict) -> dict | None:
    if (
        not isinstance(arguments, dict)
        or (profile := synthetic_profile(arguments.get("profile_id"))) is None
    ):
        return None
    profile_id = arguments["profile_id"]
    if name == "evaluate_eligibility" and set(arguments) == {"opportunity_id", "profile_id"}:
        return _evaluate(
            Chiron(data_dir, public_read_only=True),
            arguments["opportunity_id"],
            profile_id,
            profile,
        )
    if name == "recommend_opportunities" and arguments.keys() <= {"profile_id", "limit"}:
        return _recommend(
            Chiron(data_dir, public_read_only=True), profile_id, profile, arguments.get("limit", 5)
        )
    return None
