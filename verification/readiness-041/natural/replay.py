"""녹화된 도구 선택을 새 합성 계정에서 재실행하고 판정과 기록 버전을 대조한다."""

import argparse
import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from session import HERE, digest, interact, seed, snapshot

# 합성 재생 중 로컬 파일, 외부 네트워크를 다루는 다른 MCP 도구는 실행하지 않는다.
READINESS_TOOLS = {
    "list_qualification_records",
    "record_qualification",
    "find_opportunities_by_readiness",
    "assess_opportunity_readiness",
    "update_opportunity_requirement",
}


def preserves_result(captured, replayed):
    """기존 필드를 모두 대조한다. 이후 추가된 필드와 새 DB의 기록 시각은 허용한다."""
    if isinstance(captured, dict):
        return isinstance(replayed, dict) and all(
            key in replayed and (key == "updated_at" or preserves_result(value, replayed[key]))
            for key, value in captured.items()
        )
    if isinstance(captured, list):
        return (
            isinstance(replayed, list)
            and len(captured) == len(replayed)
            and all(
                preserves_result(left, right)
                for left, right in zip(captured, replayed, strict=True)
            )
        )
    return captured == replayed


async def replay(path):
    transcript = json.loads(path.read_text(encoding="utf-8"))
    turns = json.loads((HERE / "turns.json").read_text(encoding="utf-8"))
    contract = json.loads((HERE / "contract.json").read_text(encoding="utf-8"))
    if (digest(turns), digest(contract)) != (
        transcript["turns_sha256"],
        transcript["contract_sha256"],
    ):
        raise ValueError("발화 또는 채점 기준이 고정한 판본과 다릅니다.")
    events = transcript["events"]
    if digest(events) != transcript["events_sha256"]:
        raise ValueError("저장된 호출 및 답변 지문이 다릅니다.")
    with TemporaryDirectory() as base:
        folder = Path(base) / "study"
        seed(folder)
        by_turn = []
        for turn, spec in enumerate(contract["turns"], 1):
            steps = [event for event in events if event["turn"] == turn]
            results = []
            for step in steps:
                if "reply" in step:
                    continue
                if step["name"] not in READINESS_TOOLS:
                    raise ValueError("자격·준비 상태 검증 범위를 벗어난 도구 호출입니다.")
                response = await interact(folder, "call", step)
                results.append(
                    {
                        "name": step["name"],
                        "result_preserved": preserves_result(step["result"], response["result"]),
                        "returned_same_error_status": step["is_error"] == response["is_error"],
                    }
                )
            actual = snapshot(folder)
            after = steps[-1]["after"]
            states = {k: (v["status"], v["versions"]) for k, v in actual["states"].items()}
            expected_ver = int(turn >= 5)
            expected = {
                "새봄 장학금": ("ELIGIBLE" if expected_ver else "CONDITIONAL", [expected_ver]),
                "여울 장학금": ("CONDITIONAL", [0]),
            }
            expected_training = (
                []
                if turn == 1
                else [
                    {
                        "name": "계측장비 점검 실습",
                        "details": {
                            "provider": "솔빛교육원",
                            "completion_date": "2026-11-20",
                            "hours": 8,
                        },
                        "version": 1,
                    }
                ]
            )
            training = [
                {k: r[k] for k in ("name", "details", "version")} for r in actual["training"]
            ]
            writes = sum(
                r["name"] in {"record_qualification", "update_opportunity_requirement"}
                for r in results
            )
            by_turn.append(
                {
                    "turn": turn,
                    "intent": spec["intent"],
                    "actual_write_calls": writes,
                    "expected_write_calls": spec["required_writes"],
                    "state_matches_frozen_expectation": states == expected
                    and training == expected_training,
                    "same_persisted_state_as_capture": actual == after,
                    "captured_result_fields_repeat": all(r["result_preserved"] for r in results),
                    "call_error_statuses_repeat": all(
                        r["returned_same_error_status"] for r in results
                    ),
                }
            )
    return {"input": path.name, "turns": by_turn, "model_calls": 0}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    result = asyncio.run(replay(parser.parse_args().transcript))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if any(
        row["actual_write_calls"] != row["expected_write_calls"]
        or not all(
            row[k]
            for k in (
                "same_persisted_state_as_capture",
                "call_error_statuses_repeat",
                "captured_result_fields_repeat",
                "state_matches_frozen_expectation",
            )
        )
        for row in result["turns"]
    ):
        raise SystemExit(1)
