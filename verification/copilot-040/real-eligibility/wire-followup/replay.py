"""Regenerate the preregistered five tasks and score the exact first hosted response."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from measures import GOLD_SHA, INPUT_SHA, frozen, ratio, summarize  # noqa: E402
from reproduce import BENCH, GOLD, INPUT, STUDY, TEAM, checkout, sha  # noqa: E402


def read(path):
    return json.loads(path.read_bytes())


def as_bytes(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def run(*args):
    return subprocess.check_output([sys.executable, *args], text=True)


def predict(driver, engine, input_path, output, recording=None):
    mode = (
        ["--method", "hybrid", "--recording", recording]
        if recording
        else ["--method", "rules", "--emit-tasks"]
    )
    run(
        driver,
        "predict",
        "--engine-root",
        engine,
        "--input",
        input_path,
        "--product-notice-identity",
        "--experiment-id",
        "team21-followup-preregistered-wire",
        *mode,
        "--output",
        output,
    )
    return read(output)


def issued(pred):
    return {
        cid: v["extraction_task"]
        for cid, v in pred["records"].items()
        if v["extraction_task"]["supplement_requested"]
        and v["extraction_task"]["next_action"] == "ANALYZE_BOUND_EXCERPTS"
    }


def official(referee, inp, goldfile, pred_path, score_path):
    run(
        referee / BENCH / "evaluate.py",
        "score",
        "--input",
        inp,
        "--gold",
        goldfile,
        "--predictions",
        pred_path,
        "--output",
        score_path,
    )
    return json.loads(run(referee / STUDY / "team_metrics.py", score_path))


def validate_proposals(engine, rules, tasks, response):
    sys.path.insert(0, str(engine / "src"))
    from jsonschema import Draft202012Validator

    from chiron.core import ChironError
    from chiron.hybrid_extraction import review_proposal

    notes = {}
    for key, task in tasks.items():
        entry = response.get(key)
        wrapper_valid = isinstance(entry, dict) and set(entry) == {"proposal"}
        proposal = entry.get("proposal") if wrapper_valid else None
        errors = list(Draft202012Validator(task["output_schema"]).iter_errors(proposal))
        row = {
            "received_exact_wrapper": wrapper_valid,
            "schema_valid": not errors,
            "invalid_json_paths": [e.json_path for e in errors],
        }
        try:
            review = review_proposal(
                {
                    "id": task["notice_id"],
                    "official_url": task["official_url"],
                    "title": task["title"],
                    "evidence": rules["records"][key]["fields"],
                },
                proposal,
            )
        except ChironError as error:
            row.update(runtime_valid=False, exception=error.code, message=str(error))
        else:
            row.update(
                runtime_valid=True,
                status=review["status"],
                claims=review["claims"],
                decision_trace=review["decision_trace"],
            )
        notes[key] = row
    return notes


def compare(previous, current):
    old = previous["records"]
    new = current["records"]
    if set(old) != set(new) or any(
        old[k]["decisions"].keys() != new[k]["decisions"].keys()
        or old[k]["official_url"] != new[k]["official_url"]
        for k in old
    ):
        raise ValueError("Different pair identities")
    return {
        "unchanged_decisions": sum(
            v == new[cid]["decisions"][k]
            for cid, r in old.items()
            for k, v in r["decisions"].items()
        ),
        "total_decisions": sum(len(r["decisions"]) for r in old.values()),
        "unchanged_evidence_maps": sum(r["fields"] == new[cid]["fields"] for cid, r in old.items()),
        "notices": len(old),
    }


def study(work, registration, *, response_file=None, region_commit=None):
    work.mkdir(parents=True, exist_ok=True)
    packet = work / "input"
    engines = work / "engines"
    engines.mkdir(exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="local-replay-", dir=work))
    primary = checkout(engines, registration["primary_engine_commit"])
    candidate = checkout(engines, registration["engine_commit"])
    referee = checkout(engines, TEAM)
    input_path = referee / STUDY / INPUT
    data = frozen(input_path, INPUT_SHA)
    driver = primary / BENCH / "evaluate.py"
    rules = {}
    tasks = {}
    for label, engine in [("D1", primary), ("D2", candidate)]:
        rules[label] = predict(driver, engine, input_path, work / (label + "-rules.json"))
        tasks[label] = issued(rules[label])
        if (
            hashlib.sha256(as_bytes(tasks[label])).hexdigest()
            != registration[label + "_request_sha256"]
        ):
            raise ValueError(f"Different {label} request")
    if list(tasks["D1"]) != list(tasks["D2"]) or any(
        {k for k in v.keys() | tasks["D2"][case].keys() if v.get(k) != tasks["D2"][case].get(k)}
        != {"output_schema"}
        for case, v in tasks["D1"].items()
    ):
        raise ValueError("Change outside wire contract")
    prompt = HERE.parent / "D-instructions.md"
    packet.mkdir(exist_ok=True)
    if sha(prompt) != registration["prompt_sha256"]:
        raise ValueError("Prompt differs")
    for name, contents in (
        ("D.json", as_bytes(tasks["D2"])),
        ("D-instructions.md", prompt.read_bytes()),
    ):
        dest = packet / name
        if dest.exists() and dest.read_bytes() != contents:
            raise ValueError("Refusing to replace a different registered request")
        if not dest.exists():
            dest.write_bytes(contents)
    result = {
        "registered_request_sha256": registration["D2_request_sha256"],
        "registered_prompt_sha256": sha(prompt),
        "pre_model_D1_vs_D2_rules": compare(rules["D1"], rules["D2"]),
    }
    if not response_file:
        return result
    raw_bytes = response_file.read_bytes()
    result["raw_response_sha256"] = hashlib.sha256(raw_bytes).hexdigest()
    result["raw_response_bytes"] = len(raw_bytes)
    receipt = read(HERE / "response-receipt.json")
    if result["raw_response_sha256"] != receipt["raw_sha256"]:
        raise ValueError("Response differs from the frozen first D2 observation")
    try:
        response = json.loads(raw_bytes)
    except (UnicodeError, json.JSONDecodeError):
        result.update(
            outcome="invalid_json", schema_passed_among_all_issued=ratio(0, 5), decision_score=None
        )
        return result
    if not isinstance(response, dict):
        result.update(
            outcome="invalid_top_level",
            schema_passed_among_all_issued=ratio(0, 5),
            decision_score=None,
        )
        return result
    # Review source binding in the pinned engine with each raw proposal unmodified.
    request_json = work / "D2-review-input.json"
    request_json.write_bytes(
        as_bytes({"rules": rules["D2"], "tasks": tasks["D2"], "response": response})
    )
    reviews = json.loads(run("-I", __file__, "--review", candidate, request_json))
    result.update(
        extra_case_ids=sorted(set(response) - set(reviews)),
        missing_case_ids=sorted(set(reviews) - set(response)),
        by_case=reviews,
        schema_passed_among_all_issued=ratio(
            sum(v["schema_valid"] and v["received_exact_wrapper"] for v in reviews.values()),
            len(reviews),
        ),
        runtime_valid_among_all_issued=ratio(
            sum(v["runtime_valid"] for v in reviews.values()), len(reviews)
        ),
        corroborated_among_all_issued=ratio(
            sum(v.get("status") == "CORROBORATED" for v in reviews.values()), len(reviews)
        ),
    )
    if set(response) != set(reviews) or not all(
        v["received_exact_wrapper"] for v in reviews.values()
    ):
        result.update(outcome="incomplete_batch", decision_score=None)
        return result
    goldfile = referee / STUDY / GOLD
    gold = frozen(goldfile, GOLD_SHA)
    ref_recording = read(HERE.parent / "D-recording.json")
    settings = dict(
        ref_recording["settings"],
        arm="D2",
        raw_output_sha256=result["raw_response_sha256"],
        tasks_sha256=registration["D2_request_sha256"],
        product_revision=registration["engine_commit"],
    )
    raw_recording = dict(
        ref_recording,
        settings=settings,
        records={
            c["id"]: {
                "official_url": c["official_url"],
                "proposal": response[c["id"]]["proposal"] if c["id"] in response else None,
            }
            for c in data["cases"]
        },
    )
    recording = work / "D2-recording.json"
    recording.write_bytes(as_bytes(raw_recording))
    primary_d = predict(
        driver, primary, input_path, work / "D1-hybrid.json", HERE.parent / "D-recording.json"
    )
    d2path = work / "D2-hybrid.json"
    d2 = predict(driver, candidate, input_path, d2path, recording)
    prior_review = read(HERE.parent / "D-validation.json")
    if set(prior_review) != set(reviews):
        raise ValueError("D1 and D2 have different task identities")
    claims = [
        claim
        for entry in response.values()
        if isinstance(entry["proposal"], dict)
        for claim in entry["proposal"].get("claims", [])
        if isinstance(claim, dict)
    ]
    result.update(
        D1_original_wire_valid=ratio(
            sum(r["generic_envelope_valid"] for r in prior_review.values()), len(prior_review)
        ),
        D1_original_runtime_valid=ratio(
            sum("error" not in r for r in prior_review.values()), len(prior_review)
        ),
        D1_original_corroborated=ratio(
            sum(r.get("status") == "CORROBORATED" for r in prior_review.values()), len(prior_review)
        ),
        submitted_claims=len(claims),
        non_null_rule_claims=sum(c.get("rule") is not None for c in claims),
        outcome="scored_first_response",
        nominal_model_batches=1,
        comparison_to_D1_hybrid=compare(primary_d, d2),
        decision_score=official(referee, input_path, goldfile, d2path, work / "D2-score.json"),
        additional=summarize(data, gold, d2, rules["D2"]),
        vs_original_D1=summarize(data, gold, d2, primary_d)["pairwise_against_frozen_reference"],
    )
    if region_commit:
        region = checkout(engines, region_commit)
        region_rules = predict(driver, region, input_path, work / "region-rules.json")
        region_tasks = issued(region_rules)
        if as_bytes(region_tasks) != as_bytes(tasks["D2"]):
            raise ValueError(
                "Final engine issues different tasks; replay would not represent this fixed experiment"
            )
        region_d1 = predict(
            driver, region, input_path, work / "region-D1.json", HERE.parent / "D-recording.json"
        )
        region_d2 = predict(driver, region, input_path, work / "region-D2.json", recording)
        return {
            "schema": "chiron.final-development-region-replay/1",
            "primary_commit": primary.name,
            "wire_commit": candidate.name,
            "reference_input_sha256": sha(input_path),
            "D1_response_sha256": sha(HERE.parent / "D-raw.json"),
            "D2_response_sha256": result["raw_response_sha256"],
            "due_task_ids": list(region_tasks),
            "identical_task_count": len(region_tasks),
            "final_request_sha256": hashlib.sha256(as_bytes(region_tasks)).hexdigest(),
            "frozen_D2_request_sha256": registration["D2_request_sha256"],
            "final_D2_official": official(
                referee,
                input_path,
                goldfile,
                work / "region-D2.json",
                work / "region-D2-score.json",
            ),
            "commit": region.name,
            "new_hosted_calls": 0,
            "frozen_b_vs_region_rules": compare(rules["D1"], region_rules),
            "frozen_d1_vs_region_d1": compare(primary_d, region_d1),
            "wire_d2_vs_region_d2": compare(d2, region_d2),
        }
    return result


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--review":
        print(
            json.dumps(
                validate_proposals(Path(sys.argv[2]), **read(Path(sys.argv[3]))), ensure_ascii=False
            )
        )
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--workdir", type=Path, required=True)
        parser.add_argument("--response", type=Path)
        parser.add_argument("--region-commit")
        parser.add_argument("--output", type=Path, required=True)
        args = parser.parse_args()
        args.output.write_bytes(
            as_bytes(
                study(
                    args.workdir.resolve(),
                    read(HERE / "preregistration.json"),
                    response_file=args.response,
                    region_commit=args.region_commit,
                )
            )
        )
