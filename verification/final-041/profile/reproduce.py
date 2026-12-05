"""고정된 합성 사건을 실제 로컬 MCP, 개인 DB와 지원 준비 워크플로에서 재생한다."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import tempfile
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
ROOT = Path(os.environ.get("CHIRON_PROFILE_STUDY_CHECKOUT", HERE.parents[2])).resolve()
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
from chiron.application_copilot import ApplicationCopilot  # noqa: E402
from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.master_portfolio import MasterPortfolio  # noqa: E402
from chiron.qualification_access import set_qualification_access  # noqa: E402
from chiron.service import Chiron  # noqa: E402
from tests.support import BASE_TIME, LATER, notice, scan, source  # noqa: E402

PIN = "5d4175ceaacafd3c6265dd8cead6e99ecadb9cbe1901311998f20a61ca7b8f6f"


@asynccontextmanager
async def session(folder, token):
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "run_chiron.py"), "--data-dir", str(folder / "data"), "mcp", "--personal"],
        cwd=ROOT,
        env={"CHIRON_TOKEN": token, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    async with stdio_client(params) as pipes, ClientSession(*pipes) as client:
        await client.initialize()
        yield client


async def run(folder):
    raw = (HERE / "contract.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("사전 등록한 입력 또는 기대 결과가 달라졌습니다.")
    contract = json.loads(raw)
    events, checks, calls = {}, {}, []
    source_hashes = {}
    engine = Chiron(folder / "data")
    owner = engine.memory.create_account()["token"]
    other = engine.memory.create_account()["token"]
    engine.memory.put_profile(owner, {"enrollment": "enrolled"})
    for nickname, account_scope, qual_scope in (
        ("reader", "read_only", "read"),
        ("writer", "read_write", "write"),
    ):
        engine.memory.grant_client(owner, nickname, account_scope, folder / nickname)
        set_qualification_access(engine.memory, owner, nickname, qual_scope)

    def capture(key, amended=False):
        title, condition, *documents = contract["notices"][key]
        base = notice(key, title=title)
        body = "\n".join(
            [
                title,
                "지원 자격: 재학생",
                condition,
                "신청 요건은 상기 두 개가 전부이며 추가 조건 및 제외 대상과 첨부 파일은 없음.",
                *([contract["amendment"]] if amended else documents),
            ]
        )
        rec = extract_detail(base, body, source=source(), content_type="text/plain").record
        source_hashes[key + ("-amended" if amended else "")] = hashlib.sha256(
            body.encode("utf-8")
        ).hexdigest()
        engine.public.apply([scan(rec, observed=LATER if amended else BASE_TIME)])
        return rec.key

    ids = {k: capture(k) for k in contract["notices"]}

    async def call(client, tool_name, *, error=None, **args):
        response = await client.call_tool(tool_name, args)
        text = (
            " ".join(getattr(bit, "text", "") for bit in response.content)
            if response.isError
            else ""
        )
        calls.append(
            {
                "tool": tool_name,
                "error": response.isError,
                "error_code": error if error and error in text else None,
            }
        )
        if error is not None:
            return response.isError and error in text
        if response.isError:
            raise ValueError(f"{tool_name} 호출 실패. {text}")
        return response.structuredContent

    def event(name, view):
        expected, wanted = contract["stages"][name]
        questions = [q["field"] for q in view["clarification"]["user_questions"]]
        events[name] = {
            "status": view["status"],
            "source_revision": view["source_revision"],
            "requirement_states": [
                {
                    "kind": r["kind"],
                    "stage": r["stage"],
                    "status": r["status"],
                    "tracking_state": r["tracking_state"],
                }
                for r in view["requirements"]
                if r["kind"] in {"document", "nomination"}
            ],
            "questions": questions,
            "questions_text": [q["question"] for q in view["clarification"]["user_questions"]],
            "extra": list((Counter(questions) - Counter(wanted)).elements()),
            "missing": list((Counter(wanted) - Counter(questions)).elements()),
            "matches_status": view["status"] == expected,
        }
        return view

    async def assess(client, key, name):
        return event(
            name, await call(client, "assess_opportunity_readiness", opportunity_id=ids[key])
        )

    def row(view, kind):
        return next(r for r in view["requirements"] if r["kind"] == kind)

    def update_args(view, kind, state, **extra):
        req = row(view, kind)
        return dict(
            opportunity_id=view["opportunity_id"],
            requirement_id=req["id"],
            expected_source_revision=view["source_revision"],
            expected_version=req["tracking_version"],
            state=state,
            confirmed=True,
            **extra,
        )

    def report(blocked=None):
        if not blocked and (
            checks.keys() != set(contract["checks"]) or events.keys() != contract["stages"].keys()
        ):
            raise ValueError("실행 항목과 고정한 분모가 다릅니다.")
        return {
            "contract_sha256": PIN,
            "observed_source_sha256": source_hashes,
            "extraction_py_sha256": hashlib.sha256(
                (ROOT / "src/chiron/collectors/extraction.py").read_bytes()
            ).hexdigest(),
            "notices": ids,
            "blocked": blocked,
            "events": events,
            "not_observed": [name for name in contract["stages"] if name not in events],
            "checks": checks,
            "unchecked": [name for name in contract["checks"] if name not in checks],
            "mcp_calls": calls,
        }

    async with (
        session(folder, (folder / "reader").read_text().strip()) as reader,
        session(folder, (folder / "writer").read_text().strip()) as writer,
    ):
        records = await call(reader, "list_qualification_records")
        checks["빈 계정 자격 기록 없음"] = records["total"] == 0
        tools = {tool.name for tool in (await reader.list_tools()).tools}
        checks["읽기 권한에서 자격 쓰기 도구 미노출"] = {
            "record_qualification",
            "update_opportunity_requirement",
        }.isdisjoint(tools)
        course = dict(
            key="sensor",
            kind="training",
            name="센서교정 직무교육",
            expected_version=0,
            confirmed=True,
        )
        checks["읽기 권한에서 자격 쓰기 거부"] = await call(
            reader, "record_qualification", error="ACCESS_DENIED", **course
        )
        checks["확인 전 교육 저장 거부"] = await call(
            writer,
            "record_qualification",
            error="CONFIRMATION_REQUIRED",
            **(course | {"confirmed": False}),
        )
        await assess(reader, "course", "교육 미등록")
        await call(writer, "record_qualification", **course)
        stored = (await call(reader, "list_qualification_records", kind="training"))["records"]
        checks["교육 과정명만 저장"] = (
            len(stored) == 1 and stored[0]["name"] == course["name"] and stored[0]["details"] == {}
        )
        view = await assess(reader, "course", "교육 이수 확인")
        document = row(view, "document")
        checks["미제출 서류와 교육 충족 분리"] = (
            document["stage"] == "application"
            and document["mandatory"] is True
            and document["status"] != "met"
            and view["status"] == "ELIGIBLE"
        )

        award = dict(
            key="stepping-bursary",
            kind="scholarship",
            name="징검장학금",
            expected_version=0,
            confirmed=True,
        )
        selected = {"term": "2025-2", "award_status": "selected"}
        await call(writer, "record_qualification", **award, details=selected)
        await assess(reader, "award", "선정 이력만 등록")
        await call(
            writer,
            "record_qualification",
            **(award | {"key": "stepping-earlier"}),
            details={"term": "2025-1", "award_status": "received", "amount": 150000},
        )
        await assess(reader, "award", "다른 학기 수령")
        await call(
            writer,
            "record_qualification",
            **(award | {"expected_version": 1}),
            details=selected | {"award_status": "received", "amount": 180000},
        )
        await assess(reader, "award", "같은 학기 실제 입금")
        awards = (await call(reader, "list_qualification_records", kind="scholarship"))["records"]
        checks["장학 수령과 선정 및 학기 판본 대조"] = sorted(
            (
                a["details"]["term"],
                a["details"]["award_status"],
                a["details"]["amount"],
                a["version"],
            )
            for a in awards
        ) == [("2025-1", "received", 150000, 1), ("2025-2", "received", 180000, 2)]

        app = ApplicationCopilot(engine, owner)
        app.start("field", opportunity_id=ids["first"], synthetic=True)
        app.analyze("field")
        first = await assess(reader, "first", "학과 추천 전")
        ready = await call(
            writer,
            "update_opportunity_requirement",
            **update_args(first, "document", "user_confirmed"),
        )
        first = event("제출 서류 준비", ready["assessment"])
        checks["서류 준비가 해당 공고 자격을 바꾸지 않음"] = (
            row(first, "document")["status"] == "met"
            and row(first, "nomination")["status"] != "met"
            and first["status"] == "CONDITIONAL"
        )

        if not row(first, "nomination")["trackable"]:
            return report("공고에 대한 추천 기록을 연결할 수 없어 이후 상태 변경을 중단했습니다.")
        portfolio = MasterPortfolio(engine.memory)
        proof = folder / "교내추천.md"
        statement = "학과 추천 결과: 추천 확정"
        proof.write_text(f"공고 ID: {ids['first']}\n{statement}\n", encoding="utf-8")
        portfolio.import_file(owner, proof, kind="credentials")
        fact = next(f for f in portfolio.inventory(owner)["facts"] if f["quote"] == statement)
        approved = portfolio.review_fact(
            owner, fact["id"], status="user_confirmed", expected_version=fact["version"]
        )
        link = dict(evidence_fact_id=fact["id"], evidence_fact_version=approved["version"])
        result = await call(
            writer,
            "update_opportunity_requirement",
            **update_args(first, "nomination", "evidence_verified", **link),
        )
        first = event("해당 차수 추천 증빙", result["assessment"])
        checks["Copilot에 추천 충족 반영"] = (
            app.status("field")["readiness"]["status"] == "ELIGIBLE"
        )
        app.analyze("field")
        second = await call(reader, "assess_opportunity_readiness", opportunity_id=ids["second"])
        checks["다른 차수 추천 증빙 거부"] = await call(
            writer,
            "update_opportunity_requirement",
            error="EVIDENCE_REQUIRED",
            **update_args(second, "nomination", "evidence_verified", **link),
        )
        await assess(reader, "second", "다른 차수 증빙 재사용 거부 후")
        portfolio.review_fact(
            owner, fact["id"], status="revoked", expected_version=approved["version"]
        )
        first = await assess(reader, "first", "추천 증빙 철회")
        status = app.status("field")
        checks["증빙 철회 후 Copilot 재검토"] = (
            status["readiness"]["status"] == "CONDITIONAL"
            and "qualification_changed" in status["stale_reasons"]
        )
        result = await call(
            writer,
            "update_opportunity_requirement",
            **update_args(first, "nomination", "user_confirmed"),
        )
        first = event("추천 사실 재확인", result["assessment"])
        capture("first", amended=True)
        amended = await assess(reader, "first", "정정 공고 적용")
        checks["공고 정정 지문 변경"] = amended["source_revision"] != first["source_revision"]
        checks["기존 판본의 추천 갱신 거부"] = await call(
            writer,
            "update_opportunity_requirement",
            error="SOURCE_CHANGED",
            **update_args(first, "nomination", "user_confirmed"),
        )
        await assess(reader, "first", "과거 판본 쓰기 거부 후")
    checks["다른 소유자에게 자격 이력 미노출"] = (
        engine.memory.qualification_records(other)["records"] == []
    )
    return report()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    opt = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        result = asyncio.run(run(Path(tmp)))
    opt.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if (
        result["blocked"]
        or not all(result["checks"].values())
        or any(
            not e["matches_status"] or e["extra"] or e["missing"] for e in result["events"].values()
        )
    ):
        raise SystemExit(1)
