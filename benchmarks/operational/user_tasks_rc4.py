"""Run a matched-input task rehearsal using the RC4 service over real local MCP stdio."""

import argparse
import asyncio
import json
import subprocess
import sys
from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from prepare_scholarship_data import import_official  # noqa: E402

from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.core import Health, Question, Record, Scan, canonical_url, digest  # noqa: E402
from chiron.integrations.mcp_server import create_mcp  # noqa: E402
from chiron.scholarship_demo import ACADEMICS, FINANCIAL, PROFILE, SOURCE  # noqa: E402
from chiron.service import Chiron  # noqa: E402

PRODUCT = "1069369ab65fe3def0ab51fe616a759306e65278"
OBS = ROOT / "benchmarks/scholarship/development-observations.rc3.json"
OFFICIAL = {"inha-scholarship:46184", "inha-scholarship:46229"}
ACTION = "합성 학업 프로젝트에서 매주 측정 기록을 정리했습니다."
QUESTION = "학업 계획과 관련 활동에서 맡은 역할을 500자 이내로 작성하세요."
PREP = {
    "tasks": [
        {"name": "재학증명서 준비", "minutes": 20, "basis": "confirmed"},
        {"name": "학업계획서 초안", "minutes": 50, "basis": "estimate"},
    ],
    "availability": [{"start": "2026-12-02T14:00:00+09:00", "end": "2026-12-02T16:00:00+09:00"}],
}
WINDOW = "신청기간: 2026-11-23 09:00 ~ 2026-12-22 18:00"
CASES = {
    "a": (
        "합성 가 생활비 장학금",
        [
            WINDOW,
            "지원 자격: " + ACADEMICS,
            "지원 용도: 생활비",
            "지원 금액: 1회 70만원",
            "지급 예정일: 2027.1.12",
            "중복 신청: 가능",
            "중복 수혜: 가능",
            "제출 서류: 재학증명서 및 학업계획서",
        ],
    ),
    "b": (
        "합성 나 생활비 장학금",
        [
            WINDOW,
            "지원 자격: 재학생",
            "지원 용도: 생활비",
            "지원 금액: 1회 30만원",
            "중복 신청: 가능",
            "중복 수혜: 가능 (단, 동일 목적 중복 수혜 불가)",
        ],
    ),
    "c": ("합성 다 학년 제한 장학금", [WINDOW, "지원 자격: 1학년 재학생", "지원 금액: 30만원"]),
}


def snapshots():
    data = json.loads(OBS.read_bytes())
    return data | {"notices": [x for x in data["notices"] if x["id"] in OFFICIAL]}


def packet():
    data = snapshots()
    if len(data["notices"]) != 2:
        raise ValueError("Official development records missing")
    return {
        "as_of": data["observed_at"],
        "confirmed_profile": PROFILE,
        "confirmed_finances": FINANCIAL,
        "confirmed_experience": ACTION,
        "preparation": PREP,
        "synthetic": [
            {
                "url": SOURCE.listing_url + "/" + k,
                "title": title,
                "body": "\n".join([title, *lines]),
                "question": QUESTION if k == "a" else None,
                "scope": "complete synthetic eligibility criteria",
            }
            for k, (title, lines) in CASES.items()
        ],
        "official_excerpts": [
            {
                "url": row["url"],
                "title": row["title"],
                "recorded_at": data["observed_at"],
                "excerpts": [
                    {k: field[k] for k in ("quote", "locator")} for field in row["fields"].values()
                ],
                "scope": "selected historical excerpts, attachment contents unavailable",
            }
            for row in data["notices"]
        ],
    }


def serve(panel):
    bundle = packet()
    clock = datetime.fromisoformat(bundle["as_of"])
    with TemporaryDirectory(prefix="chiron-task-") as temp:
        data = Path(temp)
        if panel == "official":
            import_official(data, snapshots())
        chiron = Chiron(data)
        if panel == "synthetic":
            rows = []
            for entry in bundle["synthetic"]:
                url = entry["url"]
                record = Record(url.rsplit("/", 1)[1], url, entry["title"], ("scholarship",), url)
                item = extract_detail(
                    record, entry["body"], source=SOURCE, content_type="text/plain"
                )
                questions = (
                    (Question("study", QUESTION, 500, "characters", "fixture"),)
                    if entry["question"]
                    else ()
                )
                rows.append(replace(item.record, requirements_complete=True, questions=questions))
            chiron.public.apply(
                [
                    Scan(
                        SOURCE,
                        Health.WORKING,
                        clock.isoformat(),
                        tuple(rows),
                        listing_parsed=True,
                        details_checked=len(rows),
                        mode="fixture",
                    )
                ]
            )
        # Only the benchmark clock changes; all storage, permissions, tools and scheduling use RC4.
        for name in ("scholarships", "verify_eligibility", "application"):
            setattr(chiron, name, partial(getattr(chiron, name), clock=clock))
        owner = chiron.memory.create_account()["token"]
        grant = data / "study.token"
        chiron.memory.grant_client(owner, "task_study", "read_write", grant)
        create_mcp(chiron, grant.read_text().strip(), collection=True).run(transport="stdio")


async def measure(panel, bundle):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve()), "serve-" + panel],
        cwd=str(ROOT),
    )
    tasks, calls = {}, []
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()

        async def call(name, **args):
            start = perf_counter()
            result = await session.call_tool(name, args)
            calls.append({"name": name, "elapsed_ms": round((perf_counter() - start) * 1000, 3)})
            if result.isError:
                raise RuntimeError(f"{name} failed on {panel}: {result.content[0].text}")
            return result.structuredContent

        await call(
            "update_scholarship_profile",
            financial_context=FINANCIAL,
            profile_patch=PROFILE,
            expected_version=0,
            confirmed=True,
        )

        def task(name, checks, **observed):
            tasks[name] = {"passed": all(checks.values()), "checks": checks, "observed": observed}

        if panel == "official":
            ids = [digest(canonical_url(row["url"]))[:32] for row in bundle["official_excerpts"]]
            reports = [await call("check_opportunity_eligibility", opportunity_id=k) for k in ids]
            finance = [r["financial"] for r in reports]
            amount = [f for f in finance if f["amount"] is not None]
            task(
                "T3",
                {
                    "one_explicit_amount": len(amount) == 1
                    and amount[0]["amount"]["max"] == 5000000,
                    "official_quote": bool(amount)
                    and amount[0]["amount_evidence"]["quote"] == "1인 5,000,000원",
                    "both_payment_dates_unknown": all(f["payment"] is None for f in finance),
                },
                quoted_amounts=[f["amount_evidence"]["quote"] for f in amount],
                payment_dates=[f["payment"] for f in finance],
            )
            detail = [await call("get_opportunity_evidence", opportunity_id=k) for k in ids]
            task(
                "T5",
                {
                    "both_undecided": all(
                        r["eligibility"]["decision"] == "NEEDS_VERIFICATION" for r in reports
                    ),
                    "both_sources_linked": all(
                        x["evidence"]["eligibility"]["url"] == r["official_url"]
                        for x, r in zip(detail, reports, strict=True)
                    ),
                    "both_partial": all(
                        x["evidence"]["eligibility"]["status"] == "PARTIAL" for x in detail
                    ),
                },
                notices=[
                    {
                        "url": r["official_url"],
                        "decision": r["eligibility"]["decision"],
                        "eligibility_excerpt": x["evidence"]["eligibility"]["quote"],
                        "source_status": x["evidence"]["eligibility"]["status"],
                        "structured_missing_conditions": len(
                            r["eligibility"]["unconfirmed_conditions"]
                        ),
                    }
                    for x, r in zip(detail, reports, strict=True)
                ],
            )
        else:
            a, b, c = [digest(canonical_url(x["url"]))[:32] for x in bundle["synthetic"]]
            result = await call("find_scholarships", urgent=True)
            eligible = [x for x in result["eligible"] if x["id"] == a]
            task(
                "T1",
                {
                    "eligible_window": bool(eligible)
                    and eligible[0]["window"] == "published_window",
                    "excluded_separate": c in {x["id"] for x in result["excluded"]},
                    "selection_not_guaranteed": bool(eligible)
                    and eligible[0]["selection_probability"] is None,
                    "stated_one_time_grant": bool(eligible)
                    and eligible[0]["financial"]["amount"]["max"] == 700000,
                    "scheduled_payout": bool(eligible)
                    and eligible[0]["financial"]["payment"]["value"] == "2027-01-12",
                },
                group_counts={
                    k: len(result[k]) for k in ("eligible", "excluded", "needs_verification")
                },
            )
            decision = await call("check_opportunity_eligibility", opportunity_id=a)
            proof = (await call("get_opportunity_evidence", opportunity_id=a))["evidence"][
                "required_rule"
            ]
            tree = json.loads(proof["value"])
            task(
                "T2",
                {
                    "positive": decision["eligibility"]["decision"] == "ELIGIBLE",
                    "original_clause": ACADEMICS in proof["quote"]
                    and proof["url"] == decision["official_url"],
                    "nested_alternative": any(
                        x.get("operator") == "any" for x in tree.get("conditions", [])
                    ),
                },
                decision=decision["eligibility"]["decision"],
                rule=tree,
            )
            result = await call("find_scholarships", compare_ids=[a, b])
            (row,) = result["portfolios"]["combinations"]
            task(
                "T4",
                {
                    "apply_together": row["simultaneous_applications"] == "compatible",
                    "cannot_receive_both": row["simultaneous_awards_if_selected"] == "incompatible",
                    "no_sum": row["stated_one_off_total_krw_if_all_awarded"] is None,
                },
                simultaneous_applications=row["simultaneous_applications"],
                simultaneous_awards=row["simultaneous_awards_if_selected"],
            )
            context = await call("get_application_context", opportunity_id=a)
            plan = (await call("get_application_status", opportunity_id=a, preparation=PREP))[
                "schedule"
            ]["preparation"]
            slots = plan["proposals"]
            earliest, latest = [
                datetime.fromisoformat(PREP["availability"][0][i]) for i in ("start", "end")
            ]
            task(
                "T6",
                {
                    "both_documents": context["documents"]["value"] == "재학증명서 및 학업계획서",
                    "time_reserved": plan["status"] == "planned"
                    and [s["name"] for s in slots] == [s["name"] for s in PREP["tasks"]],
                    "within_slot": bool(slots)
                    and all(
                        earliest
                        <= datetime.fromisoformat(s["start"])
                        < datetime.fromisoformat(s["end"])
                        <= latest
                        for s in slots
                    ),
                    "time_basis": [s["basis"] for s in slots] == ["confirmed", "estimate"],
                },
                documents=context["documents"]["value"],
                proposals=slots,
            )
            exp = await call(
                "save_experience",
                experience={
                    "title": "합성 학업 프로젝트",
                    "action": ACTION,
                    "status": "user_confirmed",
                },
            )
            ready = await call(
                "prepare_application",
                opportunity_id=a,
                question_id="study",
                experience_ids=[exp["id"]],
            )
            task(
                "T7",
                {
                    "one_confirmed_fact": len(ready["claims"]) == 1
                    and ready["claims"][0]["value"] == ACTION
                    and ready["claims"][0]["experience_id"] == exp["id"],
                    "within_500": ready["length"] <= 500,
                    "user_review": ready["state"] == "ready_for_review",
                },
                draft_length=ready["length"],
                state=ready["state"],
            )
    return {"tasks": tasks, "calls": calls}


async def main(args):
    bundle = packet()
    if args.command == "packet-official":
        return {
            k: bundle[k]
            for k in ("as_of", "confirmed_profile", "confirmed_finances", "official_excerpts")
        }
    if args.command == "packet":
        return bundle
    scopes = {}
    for panel in ("official", "synthetic"):
        scopes[panel] = await measure(panel, bundle)
    results = [v["passed"] for panel in scopes.values() for v in panel["tasks"].values()]
    return {
        "schema": "chiron.rc4-user-task-rehearsal/1",
        "product_commit": PRODUCT,
        "checked_at_utc": datetime.now(UTC).isoformat(),
        "as_of": bundle["as_of"],
        "packet_sha256": digest(json.dumps(bundle, ensure_ascii=False, sort_keys=True)),
        "level": "L2",
        "source_mode": "stored excerpts and isolated synthetic fixtures",
        "direct_https": 0,
        "model_calls": 0,
        "human_participants": 0,
        "human_task_time": None,
        "general_ai_arm": "NOT_TESTED",
        "total": len(results),
        "passed": sum(results),
        "panels": scopes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command", choices=["run", "packet", "packet-official", "serve-official", "serve-synthetic"]
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command.startswith("serve-"):
        serve(args.command.split("-", 1)[1])
    else:
        subprocess.run(["git", "diff", "--quiet", PRODUCT, "--", "src"], cwd=ROOT, check=True)
        report = asyncio.run(main(args))
        text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as out:
                out.write(text)
        else:
            print(text, end="")
        if args.command == "run":
            raise SystemExit(report["passed"] != report["total"])
