"""Project MCP results onto the contest's audited, read-only public data."""

import json
import re

from official_seed import LISTING_URL, OFFICIAL_FACTS, SOURCE_ID

from chiron.scholarship_demo import ACADEMICS, SOURCE

FIXTURE_FACTS = {
    "living": ("[합성] 생활비 지원사업", "financial_support", ACADEMICS),
    "missing": (
        "[합성] 외부 동문 장학금",
        "scholarship",
        "2027년 1학기 지원구간 2구간 이하 또는 다자녀 가구",
    ),
    "work": ("[합성] 교내 근로장학생", "student_work", "재학생"),
    "excluded": ("[합성] 학년 제한 장학금", "scholarship", "1학년 재학생"),
    "loan": ("[합성] 생활비 대출", "student_loan", "재학생"),
}
CATALOG = {
    **{
        f"{SOURCE.listing_url}/{key}": {
            "title": title,
            "category": category,
            "eligibility": eligibility,
            "data_origin": "synthetic_example",
        }
        for key, (title, category, eligibility) in FIXTURE_FACTS.items()
    },
    **{
        url: {**facts, "data_origin": "publisher_snapshot"} for url, facts in OFFICIAL_FACTS.items()
    },
}
SOURCE_NAMES = {
    SOURCE.id: ("합성 시연 자료", SOURCE.listing_url),
    SOURCE_ID: ("한국장학재단 공식 공고 표본", LISTING_URL),
}
DESCRIPTIONS = {
    "search_opportunities": "검토된 공고를 검색하고 저장된 자료 범위를 표시합니다.",
    "get_opportunity": "공고 ID의 마감, 지원 조건, 확인 날짜와 원문 주소를 읽습니다.",
    "get_opportunity_evidence": "공고 ID별 항목의 출처 주소와 근거 확인 상태를 읽습니다.",
    "get_opportunity_history": "공고 ID의 저장 시각과 관측 버전을 확인합니다.",
    "get_coverage": "현재 저장된 공고 및 등록 출처 범위를 확인합니다.",
    "list_sources": "등록된 공개 출처를 확인합니다.",
    "get_source_status": "등록된 출처의 최근 관측 범위와 상태를 읽습니다.",
}
DATE = r"\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2}))?"
FIELD_STATUS = {"VERIFIED", "PARTIAL", "UNVERIFIED", "CONFLICT"}
SOURCE_STATUS = {"WORKING", "PARTIAL", "BLOCKED", "DEGRADED", "FAILED", "UNAVAILABLE", "UNVERIFIED"}
DATE_FIELDS = (
    "starts_at",
    "deadline_at",
    "documents_deadline_at",
    "published_at",
    "activity_starts_at",
    "activity_ends_at",
    "first_payday",
)


def shape(value, pattern):
    return value if isinstance(value, str) and re.fullmatch(pattern, value, re.ASCII) else None


def bounded_number(value):
    return value if type(value) is int and 0 <= value <= 1_000_000 else None


def source_record(item, source_names=SOURCE_NAMES):
    if not isinstance(item, dict) or (name := source_names.get(item.get("id"))) is None:
        return None
    status = item.get("status")
    return {
        "id": item["id"],
        "name": name[0],
        "listing_url": name[1],
        "status": status if status in SOURCE_STATUS else None,
        "observed_at": shape(item.get("observed_at"), DATE),
        "items_stored": bounded_number(item.get("items_stored")),
    }


def coverage(data, source_names=SOURCE_NAMES):
    return {
        "mode": "saved_snapshot",
        "checked_live_for_this_request": False,
        "stored_unique_opportunities": bounded_number(data.get("stored_unique_opportunities")),
        "sources": [
            out
            for item in data.get("sources", [])
            if (out := source_record(item, source_names)) is not None
        ],
    }


def field_summary(row, value, url):
    status = row.get("status")
    return {
        "status": status if status in FIELD_STATUS else "UNVERIFIED",
        "value": value,
        "url": url if row.get("url") == url else None,
        "observed_at": shape(row.get("observed_at"), DATE),
        "locator": (
            row["locator"]
            if row.get("locator")
            in {
                "공지 제목",
                "게시일",
                "학생 신청 기간",
                "서류 제출 및 가구원 동의 기간",
                "신청 대상과 가능 대학",
            }
            else shape(row.get("locator"), r"text line [0-9]{1,3}")
        ),
        "content_sha256": shape(row.get("content_sha256"), r"[0-9a-f]{64}"),
    }


def opportunity(data, catalog=CATALOG):
    evidence = data.get("evidence", {})
    url = data.get("official_url") or evidence.get("title", {}).get("url")
    if (known := catalog.get(url)) is None or not shape(data.get("id"), r"[0-9a-f]{32}"):
        return None
    fields = {
        key: field_summary(row, shape(row.get("value"), DATE), url)
        for key in DATE_FIELDS
        if (row := evidence.get(key)) is not None
    }
    for key, pattern in {
        "hourly_wage": r"[0-9][0-9,]{0,9}원",
        "work_hours": r"주 최대 [0-9]{1,2}시간",
    }.items():
        if (row := evidence.get(key)) is not None:
            fields[key] = field_summary(row, shape(row.get("value"), pattern), url)
    if (row := evidence.get("eligibility")) is not None:
        fields["eligibility"] = field_summary(row, known["eligibility"], url)
    return {
        "id": data["id"],
        "official_url": url,
        "title": known["title"],
        "category": known["category"],
        "data_origin": known["data_origin"],
        "checked_live_for_this_request": False,
        "observed_at": shape(known.get("observed_at") or data.get("last_observed_at"), DATE),
        "documents_deadline_at": shape(known.get("documents_deadline_at"), DATE),
        "published_at": shape(known.get("published_at"), DATE),
        "evidence": fields,
    }


def safe_result(tool, data, *, catalog=CATALOG, source_names=SOURCE_NAMES):
    if tool == "search_opportunities":
        return {
            "items": [
                out for item in data["items"] if (out := opportunity(item, catalog)) is not None
            ],
            "next_offset": bounded_number(data.get("next_offset")),
            "coverage": coverage(data["coverage"], source_names),
        }
    if tool in ("get_opportunity", "get_opportunity_evidence"):
        return opportunity(data, catalog)
    if tool == "get_opportunity_history":
        return {
            "id": shape(data.get("id"), r"[0-9a-f]{32}"),
            "versions": [
                {
                    "source_id": item["source_id"],
                    "version": bounded_number(item.get("version")),
                    "observed_at": shape(item.get("observed_at"), DATE),
                }
                for item in data["versions"]
                if item.get("source_id") in source_names
            ],
        }
    if tool == "list_sources":
        return {
            "sources": [
                out
                for item in data["sources"]
                if (out := source_record(item, source_names)) is not None
            ],
            "next_offset": bounded_number(data.get("next_offset")),
        }
    if tool == "get_coverage":
        return coverage(data, source_names)
    if tool == "get_source_status":
        source = source_record(data["source"], source_names)
        if source is None:
            return None
        return {
            "source": source,
            "recent_scans": [
                source_record({**item, "id": source["id"]}, source_names)
                for item in data["recent_scans"]
            ],
        }
    return None


def contest_tools(entries):
    tools = []
    for entry in entries:
        name = entry["name"]
        if name not in DESCRIPTIONS:
            continue
        schema = entry["inputSchema"]
        if name == "get_opportunity_evidence":
            schema = {
                "type": "object",
                "additionalProperties": False,
                "properties": {"opportunity_id": {"type": "string"}},
                "required": ["opportunity_id"],
            }
        tools.append(
            {
                "name": name,
                "description": DESCRIPTIONS[name],
                "inputSchema": schema,
                "annotations": {
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "openWorldHint": False,
                },
            }
        )
    return tools


def result_envelope(response, projected):
    output = projected if projected is not None else {"code": "PUBLIC_RESULT_UNAVAILABLE"}
    return {
        "jsonrpc": "2.0",
        "id": response.get("id"),
        "result": {
            "structuredContent": output,
            "isError": projected is None,
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(output, ensure_ascii=False, separators=(",", ":")),
                }
            ],
        },
    }


def safe_envelope(request, response, extra_tools=(), project=safe_result):
    if request.get("method") == "tools/list" and "result" in response:
        return {
            **response,
            "result": {"tools": [*contest_tools(response["result"]["tools"]), *extra_tools]},
        }
    if request.get("method") != "tools/call":
        if isinstance(response.get("error"), dict):
            return {
                "jsonrpc": "2.0",
                "id": response.get("id"),
                "error": {"code": -32600, "message": "Request unavailable."},
            }
        return response
    params = request.get("params", {})
    name = params.get("name")
    result = response.get("result", {})
    data = result.get("structuredContent")
    allowed = name != "get_opportunity_evidence" or set(params.get("arguments", {})) == {
        "opportunity_id"
    }
    projected = (
        project(name, data)
        if allowed and isinstance(data, dict) and not result.get("isError")
        else None
    )
    return result_envelope(response, projected)
