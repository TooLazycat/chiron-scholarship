"""Audit RC4's host-trigger and verifier without calling a model or opening independent labels."""

import argparse
import copy
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from benchmarks.scholarship.evaluate import predict, read_snapshot  # noqa: E402
from chiron.core import ChironError  # noqa: E402
from chiron.hybrid_extraction import review_proposal  # noqa: E402

ARCHIVE = ROOT / "verification/v030rc4/host-model"
PRODUCT = "1069369ab65fe3def0ab51fe616a759306e65278"


def pinned(path, expected):
    data, actual = read_snapshot(path)
    if actual != expected:
        raise ValueError(f"{path.name} differs from the frozen development experiment")
    return data


def panel(name, input_path, recording_path, experiment):
    info = experiment["panels"][name]
    inputs = pinned(input_path, info["input_sha256"])
    rec = pinned(recording_path, info["recording_sha256"])
    rules = predict(inputs, ROOT, emit_tasks=True)["records"]
    hybrid = predict(inputs, ROOT, method="hybrid", recording=rec)["records"]
    rows = {}
    for key, before in rules.items():
        task = before["extraction_task"]
        after = hybrid[key]
        model = rec["records"][key]
        if after["proposal_review"] != info["hybrid_review"][key]:
            raise ValueError("Recorded disposition no longer reproduces")
        rows[key] = {
            "segments": len(task["segments"]),
            "trigger": task["supplement_requested"],
            "trigger_reasons": task["reasons"],
            "blockers": task["blockers"],
            "standalone_model_returned_eligibility": "eligibility" in model["fields"],
            "model_proposal_claims": len(model["proposal"]["claims"]),
            "review": after["proposal_review"],
            "changed_fields": sorted(
                k
                for k in before["fields"].keys() | after["fields"].keys()
                if before["fields"].get(k) != after["fields"].get(k)
            ),
            "changed_decisions": sum(
                v != after["decisions"][k] for k, v in before["decisions"].items()
            ),
        }
    scores = read_snapshot(ARCHIVE / f"{name}-comparison.json")[0]["arms"]
    return (
        {
            "source": info["source"],
            "model": info["model"],
            "input_sha256": info["input_sha256"],
            "recording_sha256": info["recording_sha256"],
            "cases": rows,
            "historical_model_batch_predictions": info["batch_model_predictions"],
            "input_tokens": info["input_tokens"],
            "output_tokens": info["output_tokens"],
            "cost_usd": info["metered_cost_usd"],
            "eligibility_excerpt_strict": {
                a: scores[a]["scores"]["fields"]["eligibility"] for a in ("rules", "llm", "hybrid")
            },
            "decisions": {
                a: scores[a]["scores"]["eligibility"] for a in ("rules", "llm", "hybrid")
            },
        },
        rules,
        rec,
    )


def controls(rows, recording):
    cases = []
    for control, key, change in [
        ("unaltered_attachment_claim", "dev-synthetic-work", "none"),
        ("wrong_status_on_exact_quote", "dev-synthetic-work", "wrong_value"),
        ("scope_reassigned_on_exact_quote", "dev-synthetic-work", "wrong_program"),
        ("missing_required_attachment_clause", "dev-synthetic-work", "omit"),
        ("equivalent_or_in_reverse_order", "dev-synthetic-either", "reverse"),
        ("one_alternative_omitted", "dev-synthetic-or-income", "drop_alternative"),
    ]:
        saved = rows[key]
        task = saved["extraction_task"]
        source = {
            "id": key,
            "title": task["title"],
            "official_url": task["official_url"],
            "evidence": saved["fields"],
        }
        p = copy.deepcopy(recording["records"][key]["proposal"])
        claim = p["claims"][0]
        if change == "wrong_value":
            claim["rule"]["value"] = "leave"
        elif change == "wrong_program":
            claim["program"] = "프로그램 B"
        elif change == "omit":
            p["claims"] = []
        elif change == "reverse":
            claim["rule"]["conditions"].reverse()
        elif change == "drop_alternative":
            claim["rule"] = claim["rule"]["conditions"][0]
        try:
            review = review_proposal(source, p)
            status = review["status"]
            complete = review["requirements_complete"]
        except ChironError as exc:
            status, complete = exc.code, None
        cases.append(
            {
                "control": control,
                "development_notice": key,
                "production_would_request": task["supplement_requested"],
                "status": status,
                "requirements_complete": complete,
            }
        )
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--observed-dir",
        type=Path,
        help="Optional custodian's frozen development replay (input.json and recording.json)",
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    subprocess.run(["git", "diff", "--quiet", PRODUCT, "--", "src"], cwd=ROOT, check=True)
    experiment = read_snapshot(ARCHIVE / "experiment.json")[0]
    s, baseline, rec = panel(
        "synthetic",
        ROOT / "benchmarks/scholarship/host-study.synthetic.inputs.json",
        ARCHIVE / "recording.json",
        experiment,
    )
    obs = {"status": "NOT_TESTED", "reason": "Frozen observed input/recording not supplied"}
    if args.observed_dir:
        obs = panel(
            "observed",
            args.observed_dir / "input.json",
            args.observed_dir / "recording.json",
            experiment,
        )[0]
    report = {
        "schema": "chiron.rc4-hybrid-contribution/1",
        "product": PRODUCT,
        "new_model_calls": 0,
        "synthetic_development": s,
        "observed_development": obs,
        "forced_verifier_controls": controls(baseline, rec),
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(text)
    else:
        print(text, end="")
