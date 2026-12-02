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


def run(baseline, product, release="0.3.0rc6"):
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
        if release in rc6_gate.POST_ALPHA_TARGETS:
            # Exercise the panel size without using any of the independent inputs or labels.
            template = data["cases"][0]
            label = truth["cases"][0]
            for i in range(len(data["cases"]), 20):
                identity = {
                    "id": f"synthetic-size-{i}",
                    "official_url": f"https://example.edu/gate/size/{i}",
                }
                title = f"[합성] 입력 건수 시험 {i}"
                data["cases"].append(
                    template
                    | identity
                    | {"title": title, "body": template["body"].replace(template["title"], title)}
                )
                truth["cases"].append(label | identity)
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

        preflight = None
        if release in rc6_gate.POST_ALPHA_TARGETS:
            preflight = cli("rc6_gate.py", "preflight", "--input", source)
            if (
                preflight["input_sha256"] != evaluate.sha(source)
                or preflight["cohort"]["notices"] != 20
            ):
                raise ValueError("Unexpected source-only preflight")
        common = ["--input", source, "--run", run]
        engines = ["--baseline", baseline, "--product", product]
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
        sealed = cli("rc6_gate.py", "seal", *common, "--product", product)
        grade = folder / "grade.json"
        score = [
            *common,
            "--product",
            product,
            "--predictions-sha256",
            sealed["predictions_sha256"],
            "--gold",
            gold,
            "--output",
            grade,
        ]
        cli("rc6_score.py", *score)
        report = evaluate.read(grade)
        rules_status = None
        if release in rc6_gate.POST_ALPHA_TARGETS:
            modified_gold = folder / "changed-synthetic-gold.json"
            modified_gold.write_bytes(gold.read_bytes() + b"\n")
            invalid = [modified_gold if value == gold else value for value in score]
            cli("rc6_score.py", *invalid, reject="Answer key differs")
            offline = ["--input", source, "--run", folder / "rules-only"]
            rule_lock = cli(
                "rc6_gate.py",
                "freeze",
                *offline,
                *engines,
                "--gold-sha256",
                evaluate.sha(gold),
                "--partition",
                "synthetic",
                "--release",
                release,
                "--experiment",
                "scholarship-rules-only-smoke",
                "--rules-only",
            )
            offline += ["--lock-sha256", rule_lock["lock_sha256"]]
            cli("rc6_gate.py", "predict", *offline, *engines)
            rule_seal = cli("rc6_gate.py", "seal", *offline, "--product", product)
            rules_grade = folder / "rules-grade.json"
            cli(
                "rc6_score.py",
                *offline,
                "--product",
                product,
                "--predictions-sha256",
                rule_seal["predictions_sha256"],
                "--gold",
                gold,
                "--output",
                rules_grade,
            )
            rules_status = {
                arm: row["status"] for arm, row in evaluate.read(rules_grade)["arms"].items()
            }
            if rules_status != {
                "A": "MEASURED",
                "B": "MEASURED",
                "C": "NOT_TESTED",
                "D": "NOT_TESTED",
            }:
                raise ValueError("Rules-only score reported an unrun model arm")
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
            "products": {
                "A": rc6_gate.baseline_revision(release),
                "B_D": rc6_gate.target_revision(release),
            },
            **(
                {"source_only_preflight": preflight, "rules_only_arm_status": rules_status}
                if preflight
                else {}
            ),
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
                *(["changed committed synthetic gold"] if preflight else []),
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
    p.add_argument("--release", choices=rc6_gate.RELEASES, default="0.3.0rc6")
    p.add_argument("--baseline", "--rc2", dest="baseline", required=True, type=Path)
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    rc6_gate.write(a.output, run(a.baseline.resolve(), a.product.resolve(), a.release))
