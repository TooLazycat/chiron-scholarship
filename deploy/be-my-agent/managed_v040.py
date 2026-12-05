"""Be My Agent candidate backed by the published CHIRON 0.4.0 wheel."""

import re
from pathlib import Path

from anyio import CapacityLimiter, to_thread
from contest_engines import ENGINE_TOOLS, engine_result
from contest_intelligence import synthetic_profile
from contest_output import CATALOG, SOURCE_NAMES, opportunity, result_envelope, safe_envelope, shape
from contest_output import safe_result as project_public
from copilot_v040 import EDIT_LIMIT, EDIT_TEXT_LIMIT, prepare_application_demo, review_demo_writing
from managed import ManagedIngress as BaseIngress
from v040_seed import SNAPSHOT_FACTS, SNAPSHOT_SOURCE_NAMES

from chiron.core import ChironError
from chiron.integrations.remote_mcp import create_app
from chiron.service import Chiron

_PUBLIC_CATALOG = CATALOG | SNAPSHOT_FACTS
_PUBLIC_SOURCES = SOURCE_NAMES | SNAPSHOT_SOURCE_NAMES
_SCENARIO = {"type": "string", "enum": ["quality_engineer", "customer_support"]}
_DIGEST = "[a-f0-9]{64}"
_ANNOTATIONS = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}
_MAX_PARALLEL_PACKETS = CapacityLimiter(2)


def _tool(name, description, properties):
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
            "required": list(properties),
        },
        "annotations": _ANNOTATIONS,
    }


COPILOT_TOOLS = (
    _tool(
        "prepare_application_demo",
        "같은 합성 포트폴리오의 QA 엔지니어 또는 고객지원 예시를 골라 "
        "공고 분석, 네 가지 서류 초안과 검토 결과를 확인합니다.",
        {"scenario": _SCENARIO},
    ),
    _tool(
        "review_demo_writing",
        "합성 문서의 수정 제안을 원래 초안의 지문과 대조합니다. 검증 결과는 사용자 검토용입니다.",
        {
            "scenario": _SCENARIO,
            "draft_sha256": {"type": "string", "pattern": "^" + _DIGEST + "$"},
            "edits": {
                "type": "array",
                "minItems": 1,
                "maxItems": EDIT_LIMIT,
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "id": {"type": "string", "maxLength": 100, "minLength": 1},
                        "text": {"type": "string", "maxLength": EDIT_TEXT_LIMIT, "minLength": 1},
                    },
                    "required": ["id", "text"],
                },
            },
        },
    ),
)
_COPILOT_ARGUMENTS = {tool["name"]: set(tool["inputSchema"]["required"]) for tool in COPILOT_TOOLS}


def _snapshot_notice(row):
    if row is None or row.get("official_url") not in SNAPSHOT_FACTS:
        return row
    known = SNAPSHOT_FACTS[row["official_url"]]
    return {
        **row,
        "snapshot": {
            "starts_at": known["starts_at"],
            "deadline_at": known["deadline_at"],
            "deadline_precision": "datetime" if "T" in known["deadline_at"] else "date",
            "scope": known["scope"],
            "verification": known["verification"],
        },
    }


def safe_result(name, data):
    result = project_public(name, data, catalog=_PUBLIC_CATALOG, source_names=_PUBLIC_SOURCES)
    if result is None:
        return None
    if name in ("get_opportunity", "get_opportunity_evidence"):
        return _snapshot_notice(result)
    if name == "search_opportunities":
        result["items"] = [_snapshot_notice(row) for row in result["items"]]
    return result


def _extra_official_eligibility(data_dir, arguments):
    if (
        set(arguments) != {"opportunity_id", "profile_id"}
        or synthetic_profile(arguments["profile_id"]) is None
        or shape(arguments["opportunity_id"], r"[0-9a-f]{32}") is None
    ):
        return None
    item = Chiron(data_dir, public_read_only=True).public.get(arguments["opportunity_id"])
    notice = _snapshot_notice(opportunity(item, SNAPSHOT_FACTS))
    if notice is None:
        return None
    return {
        "scope": "official_snapshot_only",
        "notice": notice,
        "decision": "NEEDS_VERIFICATION",
        "reason_code": "OFFICIAL_REQUIREMENTS_PARTIAL",
    }


def _copilot(name, arguments):
    if set(arguments) != _COPILOT_ARGUMENTS[name]:
        return None
    if name == "prepare_application_demo":
        return prepare_application_demo(arguments["scenario"])
    digest = arguments["draft_sha256"]
    edits = arguments["edits"]
    if not isinstance(digest, str) or re.fullmatch(_DIGEST, digest) is None or not edits:
        return None
    return review_demo_writing(arguments["scenario"], digest, edits)


async def _project(request, response, data_dir):
    if request.get("method") != "tools/call":
        return safe_envelope(request, response, (*ENGINE_TOOLS, *COPILOT_TOOLS), safe_result)

    extended, value = await engine_result(request, response, data_dir)
    params = request.get("params")
    if not isinstance(params, dict):
        return result_envelope(response, None)
    name = params.get("name")
    if not isinstance(name, str):
        return result_envelope(response, None)
    arguments = params.get("arguments", {})
    result = response.get("result")
    accepted_frame = (
        isinstance(result, dict)
        and result.get("isError") is True
        and response.get("id") == request.get("id")
        and isinstance(arguments, dict)
    )
    if accepted_frame and value is None:
        try:
            if name in _COPILOT_ARGUMENTS:
                return result_envelope(
                    response,
                    await to_thread.run_sync(
                        _copilot, name, arguments, limiter=_MAX_PARALLEL_PACKETS
                    ),
                )
            if name == "evaluate_eligibility":
                value = await to_thread.run_sync(_extra_official_eligibility, data_dir, arguments)
        except (ChironError, OSError, ValueError, TypeError, KeyError):
            return result_envelope(response, None)
    if extended or name in _COPILOT_ARGUMENTS:
        return result_envelope(response, value)
    return safe_envelope(request, response, project=safe_result)


class ManagedIngress(BaseIngress):
    def __init__(self, public_app, data_dir):
        super().__init__(public_app, data_dir, project=_project)


if __name__ == "__main__":
    import uvicorn

    data_dir = Path("/opt/chiron/public-data")
    uvicorn.run(
        ManagedIngress(create_app(data_dir), data_dir),
        host="0.0.0.0",
        port=8000,
        proxy_headers=False,
        access_log=False,
        ws="none",
    )
