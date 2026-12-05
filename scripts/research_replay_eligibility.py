"""동결한 개발 공고 10건으로 공고 식별자와 팀원 실험 정책을 교차 실행한다."""

import argparse
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

MAIN = "f9024f41f2d3757095b15e35915ecac9878c7112"
FORK = "dff9ae9f810b4a3cba9e3aeb4459e268e3fcc3df"
INPUT = "development.real.inputs.json"
GOLD = "development.real.gold.json"
RECORDINGS = "blind-worker-2026-12-05"
POLICY = "verification/ineligible-gate-sim/policy.py"
FIXTURES = {
    INPUT: "b32ce722acdc370ba00c85d37d854b9792e5b37540eb1ad10a02bcfda8105019",
    GOLD: "0a957f257b4cdaca11cf1915cb82acf368018c4688a51bb125d102cab883a83e",
    f"{RECORDINGS}/runA.recording.json": "5d32f20a2a5ee50ab047bcb3ee67752f6c12c48e052822e30c5feb2e2dd3a198",
    f"{RECORDINGS}/runB.recording.json": "d8ceba51642dff9ecb419e203b9809e8829e6ed7dd9f746549a179a274bfba4b",
    "candidate_verifier.py": "969a1c63e1ddbe2e0e4d1ad7818f53b30b15c7422f68f7638f49c0d0d43a30a7",
}
BENCH = Path("benchmarks/scholarship")
PREDICTOR = "1783818b4fc73b2e4c0dcf9677cbb1ea543bd7b8fccaa95398f548adb049deac"
SCORER = "8a7f96a7159dfc7358ca67c7ff8b4c4bba6ced8f2dc25c3662fe0300b8e5b5f9"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def json_digest(data):
    return digest(json.dumps(data, ensure_ascii=False, sort_keys=True).encode())


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def check(root, expected):
    if git(root, "rev-parse", "HEAD").decode().strip() != expected:
        raise ValueError("제품 커밋이 다릅니다.")
    if git(root, "status", "--porcelain", "--", "src/chiron", str(BENCH)):
        raise ValueError("제품 또는 평가기 작업 트리에 변경이 있습니다.")
    for file, sha in [("evaluate.py", PREDICTOR), ("metrics.py", SCORER)]:
        if digest((root / BENCH / file).read_bytes()) != sha:
            raise ValueError("예측기 또는 채점기 지문이 다릅니다.")


def module(path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def engine_arm(engine, data, scratch, mode, native):
    driver = [sys.executable, str(engine / BENCH / "evaluate.py")]
    common = ["--input", str(data / INPUT)]
    output = scratch / "predictions.json"
    env = os.environ | {"CHIRON_RELAX_INELIGIBLE": mode, "PYTHONPATH": "", "PYTHONNOUSERSITE": "1"}
    subprocess.run(
        [
            *driver,
            "predict",
            *common,
            "--engine-root",
            str(engine),
            "--method",
            "rules",
            "--emit-tasks",
            "--experiment-id",
            "eligibility-policy-paired-development",
            *(["--product-notice-identity"] if native else []),
            "--output",
            str(output),
        ],
        check=True,
        env=env,
    )
    score = scratch / "score.json"
    subprocess.run(
        [
            *driver,
            "score",
            *common,
            "--gold",
            str(data / GOLD),
            "--predictions",
            str(output),
            "--output",
            str(score),
        ],
        check=True,
        env=env,
    )
    pred = json.loads(output.read_bytes())
    scored = json.loads(score.read_bytes())
    if not scored["input_verified"] or pred["working_engine_changes"] or pred["model_calls"] != 0:
        raise ValueError("동결 입력, 제품 또는 규칙 단독 실행 조건이 다릅니다.")
    return pred, scored


def summarize(decisions, truth):
    if decisions.keys() != truth.keys() or any(
        decisions[k].keys() != v.keys() for k, v in truth.items()
    ):
        raise ValueError("공고 또는 프로필 대응이 다릅니다.")
    counts = Counter(
        (label, decisions[c][p]) for c, profiles in truth.items() for p, label in profiles.items()
    )
    return {
        "correct": sum(n for (a, b), n in counts.items() if a == b),
        "total": sum(counts.values()),
        "false_eligible": sum(n for (a, b), n in counts.items() if a != b == "ELIGIBLE"),
        "false_ineligible": sum(n for (a, b), n in counts.items() if a != b == "INELIGIBLE"),
        "abstained": sum(n for (_, b), n in counts.items() if b == "NEEDS_VERIFICATION"),
        "confusion": {f"{a}->{b}": n for (a, b), n in sorted(counts.items())},
    }


def simulations(main, fork, data, scratch, predictions, gold, profiles):
    # 보관자의 공개 개발 전용 코드를 고정한다. 과거 모델 응답을 현재 검증기로 보내지 않는다.
    sys.path.insert(0, str(main / "src"))
    from chiron import eligibility

    if Path(eligibility.__file__).resolve() != (main / "src/chiron/eligibility.py").resolve():
        raise ValueError("시뮬레이션이 다른 제품의 규칙 평가기를 불러왔습니다.")
    source = git(fork, "show", f"{FORK}:{POLICY}")
    if digest(source) != "213ab957dea268ef1833aa7063c19bf42f4fe1bce72994e0243c8abcba990f92":
        raise ValueError("시뮬레이션 코드 지문이 다릅니다.")
    file = scratch / "policy.py"
    file.write_bytes(source)
    policy = module(file)
    grounded = module(data / "candidate_verifier.py").grounded
    recordings = [
        json.loads((data / RECORDINGS / f"run{x}.recording.json").read_bytes()) for x in "AB"
    ]
    arms = {}
    for name, kwargs in [
        ("P2", {}),
        (
            "P3",
            {
                "recA": recordings[0],
                "recB": recordings[1],
                "quote_ok": lambda leaf, quote: grounded(leaf, quote)[0],
            },
        ),
    ]:
        result = policy.run(predictions, gold, profiles, policy=name, **kwargs)
        per = result.pop("per")
        result["false_ineligible_by_development_notice"] = {
            c: count
            for c, conf in per.items()
            if (count := sum(n for (a, b), n in conf.items() if a != b == "INELIGIBLE"))
        }
        arms[name] = result
    decisions = {
        c["id"]: {
            p: policy.decide(c["fields"]["required_rule"]["value"], profile, False, "P2")
            for p, profile in profiles.items()
        }
        for c in gold["cases"]
    }
    arms["development_gold_rule_oracle"] = summarize(
        decisions, {c["id"]: c["decisions"] for c in gold["cases"]}
    )
    return arms


def run(main, fork, data, scratch):
    check(main, MAIN)
    check(fork, FORK)
    for file, sha in FIXTURES.items():
        if digest((data / file).read_bytes()) != sha:
            raise ValueError(f"개발 자료 지문 불일치: {file}")
    gold = json.loads((data / GOLD).read_bytes())
    profiles = json.loads((data / INPUT).read_bytes())["synthetic_profiles"]
    truth = {c["id"]: c["decisions"] for c in gold["cases"]}
    report = {
        "schema": "chiron.paired-development-replay/1",
        "policy_evaluation_as_of": "2026-12-04T00:00:00+09:00",
        "clock_dependency": "none_in_M08_decision_path",
        "fixtures_sha256": FIXTURES,
        "profile_mapping_sha256": json_digest(profiles),
        "predictor_sha256": PREDICTOR,
        "scorer_sha256": SCORER,
        "main_commit": MAIN,
        "experiment_commit": FORK,
        "engine_runs": {},
        "new_model_calls": 0,
    }
    default = {}
    for engine, modes in [(main, ("off",)), (fork, ("off", "safe", "full"))]:
        for mode in modes:
            for native in (False, True):
                with TemporaryDirectory(dir=scratch) as work:
                    pred, score = engine_arm(engine, data, Path(work), mode, native)
                values = {c: r["decisions"] for c, r in pred["records"].items()}
                result = summarize(values, truth)
                if score["eligibility"]["correct"] != result["correct"] or result["total"] != 70:
                    raise ValueError("동결 채점기와 직접 집계의 결과가 다릅니다.")
                name = "native_identity" if native else "historical_identity"
                key = f"{pred['engine_revision'][:7]}/{mode}/{name}"
                report["engine_runs"][key] = result | {
                    "case_records_sha256": json_digest(pred["records"]),
                    "settings_sha256": pred["run"]["settings_sha256"],
                }
                if engine == main:
                    default[name] = pred
    historical, native = default["historical_identity"], default["native_identity"]
    report["identity_differences"] = {
        c: changes
        for c, row in native["records"].items()
        if (
            changes := [
                p
                for p, d in row["decisions"].items()
                if d != historical["records"][c]["decisions"][p]
            ]
        )
    }
    report["simulations"] = simulations(main, fork, data, scratch, historical, gold, profiles)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("main", "fork", "development", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as work:
        result = run(
            args.main.resolve(), args.fork.resolve(), args.development.resolve(), Path(work)
        )
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
