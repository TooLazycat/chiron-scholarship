"""동일한 연구 커밋과 평가 시각에서 기본 판정과 증명 정책을 비교한다."""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from research_replay_eligibility import (
    FIXTURES,
    GOLD,
    INPUT,
    check,
    digest,
    git,
    json_digest,
    summarize,
)

CUTOFF = "2026-12-04T00:00:00+09:00"


def run(engine, revision, development):
    check(engine, revision)
    for name in (INPUT, GOLD):
        if digest((development / name).read_bytes()) != FIXTURES[name]:
            raise ValueError(f"동결 개발 자료 지문 불일치: {name}")
    data = json.loads((development / INPUT).read_bytes())
    sys.path.insert(0, str(engine / "src"))
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Record, Source
    from chiron.core import digest as record_digest
    from chiron.readiness import assess_readiness

    clock = datetime.fromisoformat(CUTOFF)
    profiles_digest = json_digest(data["synthetic_profiles"])
    policies = ("off", "publisher_proof")
    predictions = {mode: {} for mode in policies}
    proofs = {mode: {} for mode in policies}
    opportunities = {}
    for case in data["cases"]:
        if case.get("attachments"):
            raise ValueError("개발 원본에 첨부가 추가되었습니다.")
        url = case["official_url"]
        source = Source(
            f"eval:{record_digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        record = Record(case["id"], url, case["title"], ("scholarship",), url)
        saved = extract_detail(
            record,
            case["body"],
            source=source,
            content_type=case["content_type"],
        ).record.storage()
        opp = dict(saved, id=record.key)
        if opp.get("freshness") or any(f.get("observed_at") for f in opp["evidence"].values()):
            raise ValueError("관측 시각과 스캔 기록이 없는 개발 입력에 새 기록이 생겼습니다.")
        opportunities[case["id"]] = json_digest(opp)
        for mode in policies:
            rows = {}
            for name, profile in data["synthetic_profiles"].items():
                args = {} if mode == "off" else {"rejection_policy": mode}
                answer = assess_readiness(opp, profile, clock=clock, **args)
                rows[name] = answer["decision"]
                if "rejection_proof" in answer:
                    proofs[mode].setdefault(case["id"], {})[name] = json_digest(
                        answer["rejection_proof"]
                    )
                elif mode == "publisher_proof" and rows[name] == "INELIGIBLE":
                    raise ValueError("증명 정책이 근거 없이 부적격을 확정했습니다.")
            predictions[mode][case["id"]] = rows
            if (
                json_digest(opp) != opportunities[case["id"]]
                or json_digest(data["synthetic_profiles"]) != profiles_digest
            ):
                raise ValueError("판정 과정에서 공고 또는 프로필 입력이 바뀌었습니다.")
    gold = json.loads((development / GOLD).read_bytes())
    truth = {c["id"]: c["decisions"] for c in gold["cases"]}
    return {
        "schema": "chiron.paired-proof-policy-development/1",
        "commit": revision,
        "src_tree": git(engine, "rev-parse", "HEAD:src").decode().strip(),
        "cutoff": CUTOFF,
        "input_sha256": FIXTURES[INPUT],
        "development_gold_sha256": FIXTURES[GOLD],
        "profiles_sha256": profiles_digest,
        "identity": "native_record_key",
        "capture": {
            "notice_keys": sorted({k for c in data["cases"] for k in c}),
            "profile_keys": sorted({k for p in data["synthetic_profiles"].values() for k in p}),
            "source_scan_timestamps": None,
            "applicant_observation_timestamps": None,
            "opportunity_storage_sha256": opportunities,
            "shared_extraction_between_policies": True,
            "attachment_bytes": 0,
        },
        "entry_point": "chiron.readiness.assess_readiness",
        "new_model_calls": 0,
        "policies": {
            mode: summarize(predictions[mode], truth)
            | {
                "decisions_sha256": json_digest(predictions[mode]),
                "proof_sha256": proofs[mode],
            }
            for mode in policies
        },
        "changed_development_pairs": [
            {
                "case": c,
                "profile": p,
                "off": old,
                "publisher_proof": predictions["publisher_proof"][c][p],
            }
            for c, records in predictions["off"].items()
            for p, old in records.items()
            if predictions["publisher_proof"][c][p] != old
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.engine.resolve(), args.revision, args.development.resolve())
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
