"""Run the six scholarship rehearsal tasks over real stdio without a model or user data."""

import argparse
import asyncio
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from chiron import __version__  # noqa: E402
from chiron.scholarship_demo import FINANCIAL, PROFILE, seed_scholarship_demo  # noqa: E402
from chiron.service import Chiron  # noqa: E402


async def measure(data):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    now = datetime.now(UTC)
    chiron = Chiron(data)
    keys = seed_scholarship_demo(chiron, clock=now)
    owner = chiron.memory.create_account()["token"]
    credential = data / "demo-client.token"
    chiron.memory.grant_client(owner, "scholarship_demo", "read_write", credential)
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            str(ROOT / "run_chiron.py"),
            "--data-dir",
            str(data),
            "mcp",
            "--personal",
            "--collection",
        ],
        env={"CHIRON_TOKEN_FILE": str(credential)},
        cwd=str(data),
    )
    calls = []
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, **args):
            reply = await client.call_tool(name, args)
            if reply.isError:
                raise RuntimeError(f"{name}: failed on synthetic input")
            calls.append(name)
            return reply.structuredContent

        declared = {
            **FINANCIAL,
            "prior_awards": [{"name": "합성 생활지원 장학금", "term": "2027-1"}],
        }
        receipt = await call(
            "update_scholarship_profile",
            financial_context=declared,
            expected_version=0,
            confirmed=True,
            profile_patch=PROFILE,
        )
        if receipt.get("version") != 1 or "financial_context" in receipt:
            raise RuntimeError("Profile confirmation or data minimization failed")
        found = await call("find_scholarships", urgent=True)
        eligible = {item["id"]: item for item in found["eligible"]}
        living = eligible.get(keys["living"], {})
        decision = await call("check_opportunity_eligibility", opportunity_id=keys["living"])
        cutoff = await call("check_opportunity_eligibility", opportunity_id=keys["excluded"])
        overlap = await call("check_opportunity_eligibility", opportunity_id=keys["missing"])
        offer = await call("get_opportunity", opportunity_id=keys["living"])
        source = await call("get_opportunity_evidence", opportunity_id=keys["living"])
        work = await call("get_opportunity", opportunity_id=keys["work"])
        evidence = offer["evidence"]
        starts = evidence["starts_at"]
        close = evidence["deadline_at"]
        opened = (
            datetime.fromisoformat(starts["value"]) <= now <= datetime.fromisoformat(close["value"])
        )
        context = await call("get_application_context", opportunity_id=keys["living"])
        drafted = await call(
            "prepare_application", opportunity_id=keys["living"], question_id="study"
        )
        action = "합성 연구 활동에서 측정 기록을 정리했습니다."
        exp = await call(
            "save_experience",
            experience={
                "title": "합성 학업 활동",
                "action": action,
                "status": "user_confirmed",
            },
        )
        ready = await call(
            "prepare_application",
            opportunity_id=keys["living"],
            question_id="study",
            experience_ids=[exp["id"]],
        )
        checks = {
            "living_support_this_month": (
                living.get("window") == "published_window"
                and opened
                and living["financial"]["purpose"] == "living"
                and found["payout_total"] is None
            ),
            "no_major_restriction": (
                keys["living"] in eligible
                and decision["eligibility"]["decision"] == "ELIGIBLE"
                and cutoff["eligibility"]["decision"] == "INELIGIBLE"
            ),
            "academic_and_aid_conditions": (
                decision["eligibility"]["decision"] == "ELIGIBLE"
                and source["id"] == keys["living"]
                and source["evidence"]["required_rule"]["url"] == offer["canonical_url"]
                and all(
                    word in source["evidence"]["required_rule"]["quote"]
                    for word in ("직전 학기", "학자금 지원구간")
                )
            ),
            "concurrent_award": (
                living.get("financial", {}).get("overlap", {}).get("status") == "explicitly_allowed"
                and overlap["financial"]["overlap"]["status"] == "restricted"
                and keys["missing"] not in eligible
            ),
            "open_now_and_documents": (
                opened
                and starts["status"] == close["status"] == "VERIFIED"
                and work["evidence"]["starts_at"]["value"] == starts["value"]
                and "재학증명서" in context["documents"]["value"]
                and context["documents"]["url"] == offer["canonical_url"]
            ),
            "application_context_and_review": (
                context["opportunity"]["id"] == keys["living"]
                and context["question"]["id"] == "study"
                and context["facts"] == []
                and not drafted["claims"]
                and drafted["state"] == "needs_review"
                and ready["state"] == "ready_for_review"
                and len(ready["claims"]) == 1
                and ready["claims"][0]["experience_id"] == exp["id"]
                and ready["claims"][0]["value"] == action
                and ready["length"] <= context["question"]["limit"]
            ),
        }
        chiron.memory.revoke_client(owner, "scholarship_demo")
        revoked_tools = {tool.name for tool in (await client.list_tools()).tools}
        denied = await client.call_tool("find_scholarships", {})
        revocation_enforced = "find_scholarships" not in revoked_tools and denied.isError
    return {
        "revoked_open_session_denied": revocation_enforced,
        "schema": "chiron.scholarship-protocol/1",
        "version": __version__,
        "started_utc": now.isoformat(),
        "transport": "local_stdio",
        "level": "L2",
        "sample": "synthetic",
        "source": "fixture:campus-support",
        "notices": len(keys),
        "model_turns": 0,
        "external_api_calls": 0,
        "tool_calls": calls,
        "scenarios": checks,
        "passed": sum(checks.values()),
        "total": len(checks),
        "notes": [
            "Preselected tool calls; no natural-language tool selection.",
            "The living grant and work notice open on the same day. Payment date does not rank application start.",
            "The empty profile requires review. After recording one confirmed action, the draft cites only that action.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="chiron-scholarship-") as folder:
        report = asyncio.run(measure(Path(folder)))
    report["git_head"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    report["tracked_changes"] = bool(
        subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT)
    )
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(encoded)
    else:
        print(encoded, end="")
    return int(report["passed"] != report["total"] or not report["revoked_open_session_denied"])


if __name__ == "__main__":
    raise SystemExit(main())
