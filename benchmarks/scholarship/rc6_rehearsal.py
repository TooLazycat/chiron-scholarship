"""Exercise the RC6 preregistration CLI in a temporary lab, using published synthetic materials only."""

import argparse
import json
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import evaluate, rc6_gate
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import evaluate
    import rc6_gate

HERE = Path(__file__).resolve().parent


def run(rc2, product, release="0.3.0rc6"):
    with tempfile.TemporaryDirectory(prefix="chiron-rc6-rehearsal-") as tmp:
        folder = Path(tmp)
        run = folder / "sealed"
        data = evaluate.read(HERE / "gate.synthetic.inputs.json")
        truth = evaluate.read(HERE / "rc6-independent/smoke.synthetic.gold.json")
        # This additional public test fixture exercises the positive D routing path.
        key = "gate-semantic"
        url = "https://example.edu/gate/semantic"
        title = "[합성] 신청 절차 시험"
        body = (
            title
            + "\n지원 자격: 다음 중 하나를 충족하는 사람\n① 재학생\n② 휴학 중인 사람\n신청 기간: 2026.12.1. ~ 2026.12.20."
        )
        data["cases"].append({"id": key, "title": title, "official_url": url, "body": body})
        truth["cases"].append(
            {
                "id": key,
                "official_url": url,
                "fields": {
                    "requirements_complete": {
                        "value": True,
                        "quote": "지원 자격: 다음 중 하나를 충족하는 사람",
                        "locator": "text line 2",
                    }
                },
                "decisions": {
                    "student": "ELIGIBLE",
                    "leave": "ELIGIBLE",
                    "graduate": "INELIGIBLE",
                    "unspecified": "NEEDS_VERIFICATION",
                },
            }
        )
        source = folder / "input.json"
        gold = folder / "synthetic.gold.json"
        config = folder / "config.json"
        rc6_gate.write(source, data)
        rc6_gate.write(gold, truth)
        control = {
            "model": "synthetic fixture",
            "settings": {"host": "offline rehearsal", "repetitions": 1, "external_tools": False},
        }
        rc6_gate.write(config, control)

        def cli(tool, *args, reject=None):
            result = subprocess.run(
                [sys.executable, "-IB", str(HERE / tool), *map(str, args)],
                capture_output=True,
                text=True,
            )
            if reject:
                if result.returncode == 0 or reject not in result.stderr:
                    raise ValueError(f"Expected specific rejection: {reject}")
                return None
            if result.returncode:
                raise RuntimeError(result.stderr)
            return json.loads(result.stdout) if result.stdout.strip() else None

        common = ["--input", source, "--run", run]
        engines = ["--rc2", rc2, "--product", product]
        base = cli(
            "rc6_gate.py",
            "freeze",
            *common,
            *engines,
            "--gold-sha256",
            evaluate.sha(gold),
            "--partition",
            "synthetic",
            "--release",
            release,
            "--experiment",
            "scholarship-procedure-smoke",
            "--model-config",
            config,
        )
        common += ["--lock-sha256", base["lock_sha256"]]
        issued = cli("rc6_gate.py", "predict", *common, *engines)
        cp = evaluate.read(run / "C-request.json")
        dp = evaluate.read(run / "D-request.json")
        if (
            set(dp) != {key}
            or cp["synthetic_profiles"] != data["synthetic_profiles"]
            or "synthetic_profiles" in dp[key]
        ):
            raise ValueError("Unexpected model routing or profile scope")
        bad = folder / "changed.json"
        rc6_gate.write(bad, {**data, "synthetic_profiles": {"different": {}}})
        cli(
            "rc6_gate.py",
            "predict",
            "--input",
            bad,
            *common[2:],
            *engines,
            reject="Sources, attachments or profiles changed",
        )
        for arm in ("C", "D"):
            if arm == "C":
                # Deliberate abstention stub demonstrates transport, never a model prediction.
                response = {
                    doc["id"]: {
                        "official_url": doc["official_url"],
                        "fields": {},
                        "requirements_complete": None,
                        "decisions": {p: "NEEDS_VERIFICATION" for p in data["synthetic_profiles"]},
                    }
                    for doc in data["cases"]
                }
            else:
                task = dp[key]["task"]
                claims = [
                    {k: segment[k] for k in ("segment_id", "role", "program", "locator", "quote")}
                    | {"rule": {"kind": "enrollment", "value": status}}
                    for segment, status in zip(task["segments"], ("enrolled", "leave"), strict=True)
                ]
                response = {
                    key: {
                        "schema": "chiron.eligibility-proposal/1",
                        **{k: task[k] for k in ("notice_id", "official_url", "task_sha256")},
                        "claims": claims,
                    }
                }
            raw = folder / f"{arm}.json"
            rc6_gate.write(raw, response)
            meta = {
                **control,
                "session_id": "fixture-" + arm,
                "provenance": "synthetic_response",
                "request_sha256": issued["requests"][arm + "-request.json"],
                "response_sha256": evaluate.sha(raw),
                "prompt_sha256": evaluate.sha(HERE / rc6_gate.PROMPTS[arm]),
                "usage": {
                    "model_calls": 0,
                    "input_tokens": None,
                    "output_tokens": None,
                    "cost_usd": None,
                },
                "elapsed_seconds": None,
            }
            receipt = folder / f"{arm}-meta.json"
            rc6_gate.write(receipt, meta)
            cmd = ["record", *common, "--arm", arm, "--product", product, "--response", raw]
            if arm == "C":
                fake = folder / "mismatch-receipt.json"
                rc6_gate.write(fake, meta | {"request_sha256": "0" * 64})
                cli("rc6_gate.py", *cmd, "--receipt", fake, reject="Model receipt must bind")
            cli("rc6_gate.py", *cmd, "--receipt", receipt)
        sealed = cli("rc6_gate.py", "seal", *common)
        grade = folder / "grade.json"
        score = [
            *common,
            "--predictions-sha256",
            sealed["predictions_sha256"],
            "--gold",
            gold,
            "--output",
            grade,
        ]
        cli("rc6_score.py", *score)
        report = evaluate.read(grade)
        case_d = evaluate.read(run / "D.json")["records"][key]
        if (
            case_d.get("proposal_review") != "CORROBORATED"
            or case_d["decisions"]["leave"] != "ELIGIBLE"
        ):
            raise ValueError("Frozen product did not review and use the synthetic D proposal")
        predicted = run / "C.json"
        stamped = evaluate.read(predicted)
        stamped["records"][key]["requirements_complete"] = True
        predicted.write_text(json.dumps(stamped), encoding="utf-8")
        cli("rc6_score.py", *score, reject="Standalone prediction differs from raw model output")
        return {
            "schema": "chiron.rc6-rehearsal/1",
            "partition": "synthetic",
            "release": release,
            "completed": True,
            "products": {"A": rc6_gate.RC2, "B_D": rc6_gate.target_revision(release)},
            "source_cases": len(data["cases"]),
            "profiles": len(data["synthetic_profiles"]),
            "attachments": sum(len(x.get("attachments", [])) for x in data["cases"]),
            "request_count_D": len(dp),
            "product_replay_seconds": issued["product_replay_seconds"],
            "actual_model_calls": 0,
            "independent_cases_accessed": 0,
            "arm_status": {arm: entry["status"] for arm, entry in report["arms"].items()},
            "positive_D_fixture_review": case_d["proposal_review"],
            "negative_controls": [
                "changed input",
                "different request receipt",
                "modified sealed predictions",
            ],
            "harness": evaluate.read(run / "lock.json")["harness"],
            "environment": rc6_gate.environment(),
            "input_sha256": evaluate.sha(source),
            "gold_sha256": evaluate.sha(gold),
            "lock_sha256": base["lock_sha256"],
            "predictions_sha256": sealed["predictions_sha256"],
        }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--product", "--rc6", dest="product", required=True, type=Path)
    p.add_argument("--release", choices=("0.3.0rc6", "0.3.1"), default="0.3.0rc6")
    for name in ("rc2", "output"):
        p.add_argument("--" + name, required=True, type=Path)
    a = p.parse_args()
    rc6_gate.write(a.output, run(a.rc2.resolve(), a.product.resolve(), a.release))
