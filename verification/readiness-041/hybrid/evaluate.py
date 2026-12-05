"""개발 공고 보완 요청을 등록하거나 같은 요청의 첫 모델 응답을 재채점한다."""

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
HISTORICAL = ROOT / "verification/copilot-040/real-eligibility"
sys.path[:0] = [str(HISTORICAL), str(HISTORICAL / "wire-followup")]

from measures import GOLD_SHA, INPUT_SHA, frozen, ratio, summarize  # noqa: E402
from replay import as_bytes, compare, issued, official, predict, validate_proposals  # noqa: E402
from reproduce import BENCH, GOLD, INPUT, STUDY, TEAM, checkout, sha  # noqa: E402

PROMPT = HISTORICAL / "D-instructions.md"
PINS = json.loads((HISTORICAL / "necessary-study/registration.json").read_bytes())


def registration(tasks):
    return {
        "protocol": "chiron.readiness-hybrid/1",
        "input_sha256": INPUT_SHA,
        "request_sha256": hashlib.sha256(as_bytes(tasks)).hexdigest(),
        "prompt_sha256": sha(PROMPT),
        "issued_task_sha256": {key: item["task_sha256"] for key, item in tasks.items()},
        "segments": sum(len(item["segments"]) for item in tasks.values()),
        "method": (
            "이력 없는 Work 모델에 고정 지침과 제품이 발급한 요청 전체만 제공한다. "
            "모델이 작성한 최초 JSON의 원시 바이트를 저장한다. 제품 notice_id로 일대일 대응한다. "
            "누락, 중복 또는 불일치하는 응답은 수정하거나 재요청하지 않는다."
        ),
        "provider": "ChatGPT Work",
        "model_override": None,
        "provider_snapshot": None,
        "temperature": None,
        "reasoning_effort": None,
        "seed": None,
        "maximum_batches": 1,
    }


def verify_response(raw, tasks):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("모델 응답에 중복 키가 있습니다.")
            result[key] = value
        return result

    response = json.loads(raw, object_pairs_hook=unique_pairs)
    native_ids = {task["notice_id"]: key for key, task in tasks.items()}
    if (
        len(native_ids) != len(tasks)
        or not isinstance(response, dict)
        or response.keys() != native_ids.keys()
    ):
        raise ValueError("응답과 발급 목록의 공고 ID가 일치하지 않습니다.")
    mapped = {}
    for notice_id, entry in response.items():
        case = native_ids[notice_id]
        if not isinstance(entry, dict) or entry.keys() != {"proposal"}:
            raise ValueError("응답 레코드의 외부 구조가 일치하지 않습니다.")
        proposal = entry["proposal"]
        if not isinstance(proposal, dict) or any(
            proposal.get(key) != tasks[case][key]
            for key in ("notice_id", "official_url", "task_sha256")
        ):
            raise ValueError("모델 제안의 공고, URL 또는 발급 지문이 일치하지 않습니다.")
        mapped[case] = entry
    return mapped


def score(engine, driver, team, rules, datafile, data, tasks, reg, raw, scratch):
    result = {
        "protocol": reg["protocol"],
        "request_sha256": reg["request_sha256"],
        "prompt_sha256": reg["prompt_sha256"],
        "raw_response_sha256": sha(raw),
        "engine_source_sha256": rules["engine_source_sha256"],
        "input_notices": len(data["cases"]),
        "issued_notices": len(tasks),
        "issued_segments": reg["segments"],
        "work_model_batches_recorded": 1,
        "calls_during_replay": 0,
        "tokens": None,
        "cost_usd": None,
    }
    try:
        entries = verify_response(raw.read_bytes(), tasks)
    except (ValueError, UnicodeError) as exc:
        return result | {"outcome": "invalid_response", "reason": str(exc)}
    reviews = validate_proposals(engine, rules, tasks, entries)
    recording = {
        "schema": "chiron.scholarship-recording/1",
        "input_sha256": INPUT_SHA,
        "provenance": "host_model",
        "model": "ChatGPT Work (모델 배포 판본 미공개)",
        "prompt_sha256": reg["prompt_sha256"],
        "settings": {
            "arm": "readiness-validation",
            "request_sha256": reg["request_sha256"],
            "raw_response_sha256": sha(raw),
            "temperature": None,
            "reasoning_effort": None,
            "seed": None,
        },
        "usage": {"model_calls": 1, "input_tokens": None, "output_tokens": None, "cost_usd": None},
        "records": {
            c["id"]: {
                "official_url": c["official_url"],
                "proposal": entries.get(c["id"], {}).get("proposal"),
            }
            for c in data["cases"]
        },
    }
    path = scratch / "recording.json"
    path.write_bytes(as_bytes(recording))
    predictions = scratch / "hybrid.json"
    hybrid = predict(driver, engine, datafile, predictions, path)
    goldfile = team / STUDY / GOLD
    gold = frozen(goldfile, GOLD_SHA)
    summary = summarize(data, gold, hybrid, rules)
    return result | {
        "outcome": "scored_first_response",
        "schema_valid": ratio(sum(r["schema_valid"] for r in reviews.values()), len(tasks)),
        "runtime_valid": ratio(sum(r["runtime_valid"] for r in reviews.values()), len(tasks)),
        "corroborated": ratio(
            sum(r.get("status") == "CORROBORATED" for r in reviews.values()), len(tasks)
        ),
        "reviews": reviews,
        "decision_score": official(team, datafile, goldfile, predictions, scratch / "score.json"),
        "rules_vs_hybrid": compare(rules, hybrid),
        "judgement_changes": summary["pairwise_against_frozen_reference"],
        "strict_typed_leaf_recall": summary["supported_leaf_recall_strict_path"],
        "eligible_missed": summary["eligible_missed"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["prepare", "score"])
    parser.add_argument("--engine", type=Path, default=ROOT)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--registration", type=Path, required=True)
    parser.add_argument("--batch", type=Path)
    parser.add_argument("--response", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    driver = checkout(args.cache, PINS["baseline"]) / BENCH / "evaluate.py"
    team = checkout(args.cache, TEAM)
    datafile = team / STUDY / INPUT
    if sha(driver) != PINS["predictor"]["script_sha256"]:
        raise ValueError("예측기의 지문이 고정 판본과 다릅니다.")
    data = frozen(datafile, INPUT_SHA)
    with tempfile.TemporaryDirectory(dir=args.cache) as tmp:
        scratch = Path(tmp)
        rules = predict(driver, args.engine.resolve(), datafile, scratch / "rules.json")
        tasks = issued(rules)
        reg = registration(tasks)
        if args.operation == "prepare":
            if not args.batch:
                parser.error("prepare에는 --batch가 필요합니다.")
            args.batch.mkdir(parents=True, exist_ok=True)
            with (args.batch / "D.json").open("xb") as target:
                target.write(as_bytes(tasks))
            with (args.batch / "D-instructions.md").open("xb") as target:
                target.write(PROMPT.read_bytes())
            with args.registration.open("xb") as target:
                target.write(as_bytes(reg))
            return
        if not args.response or not args.output:
            parser.error("score에는 --response와 --output이 필요합니다.")
        saved = json.loads(args.registration.read_bytes())
        if saved != reg:
            raise ValueError("사전 등록된 지문과 재생성한 요청이 달라 응답을 재생하지 않았습니다.")
        result = score(
            args.engine.resolve(),
            driver,
            team,
            rules,
            datafile,
            data,
            tasks,
            reg,
            args.response,
            scratch,
        )
        args.output.write_bytes(as_bytes(result))


if __name__ == "__main__":
    main()
