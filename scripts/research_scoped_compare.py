"""고정 개발 자료와 합성 반례에서 같은 저장형 입력으로 다섯 정책을 대조한다."""

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from research_metrics import aggregate, decision_counts
from research_replay_candidate import CUTOFF
from research_replay_eligibility import FIXTURES, FORK, GOLD, INPUT, check, digest, git, json_digest

HERE = Path(__file__).resolve()
CONTRAST = HERE.parents[1] / "verification/copilot-040/real-eligibility/necessary-study"
CONTROLS = HERE.parents[1] / "verification/scoped-eligibility/controls"
CONTROL_HASHES = {
    "cases.json": "82fb62d34ea124c04b25b38b0bf5bb4bd6a5bd1e071d5d733a1bac6203f9687a",
    "scope-cases.json": "421cdc9f46d13a11e2c6e1853775b48e270b1c44d96b2fa3455f5bb98ed999fc",
}
PARAPHRASES = CONTROLS.parent / "paraphrases/cases.json"
PARAPHRASE_SHA = "a24dabc99c873c906e41da45df4e005c8131404318abb1f731cd432c494124a2"
ARMS = ("off", "publisher_proof", "scoped_necessity", "safe", "full")
CLOSURE_ARMS = {"publisher_proof", "scoped_necessity"}
CONTRAST_INPUT = "a7e66b156973b9715c74414fe414214b329486f7d50a86e50f60720429959e25"
CONTRAST_LABELS = "d8ffb6dd88c823db893fc62bf2a7886131354975d3206fdd3095eefdf66bdf8b"


def pinned(path, sha):
    content = path.read_bytes()
    if digest(content) != sha:
        raise ValueError(f"등록한 개발 자료와 지문이 다릅니다: {path.name}")
    return json.loads(content)


def capture(data, scoped):
    from chiron.collectors.extraction import extract_detail
    from chiron.core import Record, Source
    from chiron.core import digest as record_digest

    notices = {}
    for case in data["cases"]:
        if case.get("attachments"):
            raise ValueError("등록한 본문 전용 패널에 첨부 바이트가 추가되었습니다.")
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
        options = {"capture_necessity": True} if scoped else {}
        detail = extract_detail(
            record, case["body"], source=source, content_type=case["content_type"], **options
        )
        opp = dict(detail.record.storage(), id=record.key)
        if opp.get("freshness") or any(f.get("observed_at") for f in opp["evidence"].values()):
            raise ValueError("수집 관측시각이 없는 고정 입력에 스캔 기록이 생겼습니다.")
        notices[case["id"]] = {
            "opportunity": opp,
            "profiles": data["synthetic_profiles"],
            "clock": CUTOFF,
        }
    return notices


def control_snapshot(inputs):
    sys.path.insert(1, str(CONTROLS))
    from run_controls import prepare

    snapshot = {}
    with TemporaryDirectory() as tmp:
        for case in inputs["cases"]:
            opportunity, profile, clock = prepare(
                case, inputs["defaults"], Path(tmp) / case["id"], capture_necessity=True
            )
            snapshot[case["id"]] = {
                "opportunity": opportunity,
                "profiles": {"applicant": profile},
                "clock": clock.isoformat(),
            }
    return snapshot


def predict(snapshot, mode):
    from chiron.readiness import assess_readiness

    # 실험 포크는 프로세스 시작 시 환경 변수를 읽고, 새 연구 후보는 호출 인자를 읽는다.
    options = {"rejection_policy": mode} if mode in CLOSURE_ARMS else {}
    checksum = json_digest(snapshot)
    decisions, proofs, methods = {}, {}, {}
    for case, row in snapshot.items():
        opportunity = row["opportunity"]
        clock = datetime.fromisoformat(row["clock"])
        decisions[case] = {}
        for name, profile in row["profiles"].items():
            answer = assess_readiness(opportunity, profile, clock=clock, **options)
            decisions[case][name] = answer["decision"]
            if answer["decision"] == "INELIGIBLE" and mode in CLOSURE_ARMS:
                proof = answer.get("rejection_proof") or {}
                policy = proof.get("policy")
                allowed = CLOSURE_ARMS if mode == "scoped_necessity" else {mode}
                if policy not in allowed or proof.get("opportunity_id") != opportunity["id"]:
                    raise ValueError("연구 정책의 부적격 판정에 해당 공고의 증명이 없습니다.")
                proofs.setdefault(case, {})[name] = json_digest(proof)
                methods.setdefault(case, {})[name] = policy
    if json_digest(snapshot) != checksum:
        raise ValueError("판정 중에 저장형 입력이 바뀌었습니다.")
    return {
        "snapshot_sha256": checksum,
        "decisions": decisions,
        "proof_sha256": proofs,
        "proof_policy": methods,
    }


def worker(engine, mode, payload):
    env = os.environ | {
        "CHIRON_RELAX_INELIGIBLE": mode if mode in {"safe", "full"} else "off",
        "PYTHONNOUSERSITE": "1",
        "PYTHONPATH": "",
    }
    return json.loads(
        subprocess.check_output(
            [sys.executable, str(HERE), "--worker", str(engine), mode],
            input=json.dumps(payload, ensure_ascii=False).encode(),
            env=env,
        )
    )


def evaluated_arms(engine, fork, snapshot):
    registered = {k: set(row["profiles"]) for k, row in snapshot.items()}
    checksum = json_digest(snapshot)
    arms = {}
    for mode in ARMS:
        product = fork if mode in {"safe", "full"} else engine
        result = worker(product, mode, snapshot)
        if result.pop("snapshot_sha256") != checksum:
            raise ValueError("정책에 전달한 입력이 다릅니다.")
        if registered != {k: set(v) for k, v in result["decisions"].items()}:
            raise ValueError("엔진이 등록 사례에 응답하지 않았습니다.")
        if mode not in CLOSURE_ARMS:
            result["proof_sha256"] = None
            result["proof_policy"] = None
        arms[mode] = {
            "commit": git(product, "rev-parse", "HEAD").decode().strip(),
            "decisions_sha256": json_digest(result["decisions"]),
            **result,
        }
    return arms


def compare(engine, fork, inputs, truth, input_sha, gold_sha):
    snapshot = worker(engine, "capture_scoped", inputs)
    default_snapshot = worker(engine, "capture", inputs)
    fork_snapshot = worker(fork, "capture", inputs)
    if snapshot.keys() != truth.keys() or any(
        snapshot[k]["profiles"].keys() != labels.keys() for k, labels in truth.items()
    ):
        raise ValueError("고정 프로필, 공고 ID와 채점의 사례 대응이 다릅니다.")
    arms = evaluated_arms(engine, fork, snapshot)
    native_default = worker(engine, "off", default_snapshot)["decisions"]
    for arm in arms.values():
        decisions = arm["decisions"]
        arm["confusion"] = dict(
            sorted(
                Counter(
                    f"{truth[c][p]}->{d}" for c, rows in decisions.items() for p, d in rows.items()
                ).items()
            )
        )
        notices = []
        for k, expected in truth.items():
            counts = decision_counts(expected, decisions[k])
            counts["definitive_decision_coverage"] = (
                sum(d in {"ELIGIBLE", "INELIGIBLE"} for d in decisions[k].values()),
                len(expected),
            )
            notices.append(counts)
        arm["metrics"] = aggregate(notices)
        off = arms["off"]["decisions"]
        arm["paired_vs_off"] = {
            "changed": sum(d != off[c][p] for c, r in decisions.items() for p, d in r.items()),
            "corrected": sum(
                d == truth[c][p] != off[c][p] for c, r in decisions.items() for p, d in r.items()
            ),
            "regressed": sum(
                d != truth[c][p] == off[c][p] for c, r in decisions.items() for p, d in r.items()
            ),
        }
    return {
        "source_inputs_sha256": input_sha,
        "labels_sha256": gold_sha,
        "as_of": CUTOFF,
        "snapshot_sha256": json_digest(snapshot),
        "default_capture_sha256": json_digest(default_snapshot),
        "fork_default_capture_sha256": json_digest(fork_snapshot),
        "default_capture_engine_parity": default_snapshot == fork_snapshot,
        "default_decisions_unchanged_by_opt_in_capture": native_default == arms["off"]["decisions"],
        "profile_mapping_sha256": json_digest(inputs["synthetic_profiles"]),
        "registered_notices": len(snapshot),
        "registered_pairs": sum(map(len, truth.values())),
        "notice_storage_sha256": {k: json_digest(v["opportunity"]) for k, v in snapshot.items()},
        "scoped_capture_changes": [k for k, v in snapshot.items() if v != default_snapshot[k]],
        "source_scan_timestamps": None,
        "applicant_observation_timestamps": None,
        "arms": arms,
    }


def controls(engine, fork, *, paraphrases=False):
    base = pinned(CONTROLS / "cases.json", CONTROL_HASHES["cases.json"])
    if paraphrases:
        extra = pinned(PARAPHRASES, PARAPHRASE_SHA)
        if extra["shared_profile_and_clock_sha256"] != CONTROL_HASHES["cases.json"]:
            raise ValueError("표현 대조 자료가 다른 프로필이나 평가 시각을 참조합니다.")
        rows = extra["cases"]
        fixture_hashes = {
            "defaults_cases_sha256": CONTROL_HASHES["cases.json"],
            "paraphrases/cases.json": PARAPHRASE_SHA,
        }
    else:
        extra = pinned(CONTROLS / "scope-cases.json", CONTROL_HASHES["scope-cases.json"])
        if extra["base_cases_sha256"] != CONTROL_HASHES["cases.json"]:
            raise ValueError("합성 추가 패널이 다른 기초 자료를 참조합니다.")
        rows = [*base["cases"], *extra["cases"]]
        fixture_hashes = CONTROL_HASHES
    sys.path.insert(1, str(CONTROLS))
    from run_controls import blind

    defaults = {k: v for k, v in base.items() if k != "cases"}
    truth = {c["id"]: c["expectation"] for c in rows}
    packet = {"defaults": defaults, "cases": [blind(c) for c in rows]}
    if len(truth) != len(rows) or any("expectation" in c or "basis" in c for c in packet["cases"]):
        raise ValueError("합성 예측 입력의 식별자 또는 정답 경계 오류")
    snapshot = worker(engine, "controls", packet)
    arms = evaluated_arms(engine, fork, snapshot)
    groups = Counter(truth.values())
    for arm in arms.values():
        decisions = {k: v["applicant"] for k, v in arm["decisions"].items()}
        wrong = [
            k for k, d in decisions.items() if d == "INELIGIBLE" and truth[k] == "must_not_reject"
        ]
        found = [
            k for k, d in decisions.items() if d == "INELIGIBLE" and truth[k] == "reject_with_proof"
        ]
        arm["rejection_assertions"] = {
            "false_rejections": [len(wrong), groups["must_not_reject"]],
            "false_rejection_cases": wrong,
            "positive_rejections": [len(found), groups["reject_with_proof"]],
            "positive_rejections_with_proof": [
                sum(k in (arm["proof_sha256"] or {}) for k in found),
                groups["reject_with_proof"],
            ],
            "nonrejection_or_rejection_behavior_correct": [
                groups["must_not_reject"] - len(wrong) + len(found),
                len(rows),
            ],
            "abstained": sum(
                d in {"NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"} for d in decisions.values()
            ),
        }
    return {
        "fixtures_sha256": fixture_hashes,
        "materializer_sha256": digest((CONTROLS / "run_controls.py").read_bytes()),
        "registered_cases": len(rows),
        "as_of": defaults["evaluation_at"],
        "synthetic_observed_at": defaults["observed_at"],
        "packet_sha256": json_digest(packet),
        "snapshot_sha256": json_digest(snapshot),
        "registered_assertions": truth,
        "arms": arms,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--fork", type=Path, required=True)
    parser.add_argument("--development", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    candidate, fork = args.engine.resolve(), args.fork.resolve()
    check(candidate, args.revision)
    check(fork, FORK)
    dev_inputs = pinned(args.development / INPUT, FIXTURES[INPUT])
    dev_truth = pinned(args.development / GOLD, FIXTURES[GOLD])
    probes = pinned(CONTRAST / "contrast-inputs.json", CONTRAST_INPUT)
    probe_truth = pinned(CONTRAST / "contrast-labels.json", CONTRAST_LABELS)
    report = {
        "schema": "chiron.scoped-eligibility-comparison/1",
        "candidate": args.revision,
        "fork": FORK,
        "entry_point": "chiron.readiness.assess_readiness",
        "decision_field": "decision",
        "identity": "native_record_key",
        "harness_sha256": digest(HERE.read_bytes()),
        "scorer_sha256": digest(HERE.with_name("research_metrics.py").read_bytes()),
        "new_model_calls": 0,
        "preregistered_synthetic_controls": controls(candidate, fork),
        "synthetic_paraphrases": controls(candidate, fork, paraphrases=True),
        "development": compare(
            candidate,
            fork,
            dev_inputs,
            {c["id"]: c["decisions"] for c in dev_truth["cases"]},
            FIXTURES[INPUT],
            FIXTURES[GOLD],
        ),
        "synthetic_contrasts": compare(
            candidate, fork, probes, probe_truth["decisions"], CONTRAST_INPUT, CONTRAST_LABELS
        ),
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        root, mode = Path(sys.argv[2]), sys.argv[3]
        sys.path.insert(0, str(root / "src"))
        from chiron import readiness

        if Path(readiness.__file__).resolve() != (root / "src/chiron/readiness.py").resolve():
            raise ValueError("격리된 제품 외부의 판정 엔진이 로드됐습니다.")
        data = json.load(sys.stdin)
        if mode in {"capture", "capture_scoped"}:
            value = capture(data, scoped=mode == "capture_scoped")
        elif mode == "controls":
            value = control_snapshot(data)
        elif mode in ARMS:
            value = predict(data, mode)
        else:
            raise ValueError("등록되지 않은 비교 정책입니다.")
        print(json.dumps(value, ensure_ascii=False))
    else:
        main()
