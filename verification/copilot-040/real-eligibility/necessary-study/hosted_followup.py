"""Score the first Work-model response against exactly the five tasks the product issued."""

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent / "wire-followup"))
from measures import GOLD_SHA, INPUT_SHA, frozen, ratio, summarize  # noqa: E402
from replay import as_bytes, compare, issued, official, predict, validate_proposals  # noqa: E402
from reproduce import BENCH, GOLD, INPUT, ROOT, STUDY, TEAM, checkout, sha  # noqa: E402


def read(path):
    return json.loads(path.read_bytes())


def run(candidate, workdir, raw):
    reg = read(HERE / "D3-registration.json")
    parent_reg = read(HERE / "registration.json")
    team = checkout(workdir, TEAM)
    driver = checkout(workdir, parent_reg["baseline"]) / BENCH / "evaluate.py"
    engine = checkout(workdir, candidate)
    datafile = team / STUDY / INPUT
    goldfile = team / STUDY / GOLD
    data = frozen(datafile, INPUT_SHA)
    prompt = HERE.parent / "D-instructions.md"
    if (
        sha(prompt) != reg["prompt_sha256"]
        or sha(driver) != parent_reg["predictor"]["script_sha256"]
    ):
        raise ValueError("The registered instructions or prediction driver differ")
    with tempfile.TemporaryDirectory(dir=workdir) as tmp:
        scratch = Path(tmp)
        rules = predict(driver, engine, datafile, scratch / "rules.json")
        tasks = issued(rules)
        request_sha = hashlib.sha256(as_bytes(tasks)).hexdigest()
        result = {
            "protocol": reg["protocol"],
            "product": engine.name,
            "engine_source_sha256": rules["engine_source_sha256"],
            "request_sha256": request_sha,
            "registered_request_sha256": reg["request_sha256"],
            "prompt_sha256": sha(prompt),
            "response_sha256": sha(raw),
            "historical_model_batches": 1,
            "new_calls_during_replay": 0,
            "provider_snapshot": None,
            "cost_usd": None,
            "tokens": None,
        }
        if request_sha != reg["request_sha256"] or list(tasks) != reg["issued_case_ids"]:
            return dict(result, outcome="tasks_changed_no_replay")
        try:
            response = read(raw)
        except (UnicodeError, json.JSONDecodeError):
            return dict(result, outcome="invalid_response_json")
        if not isinstance(response, dict) or any(
            not isinstance(v, dict) or v.keys() != {"proposal"} for v in response.values()
        ):
            return dict(result, outcome="invalid_response_envelope")
        exact_case_keys = response.keys() == tasks.keys()
        ids = {t["notice_id"]: case for case, t in tasks.items()}
        result["historical_case_key_envelope"] = "valid" if exact_case_keys else "invalid"
        if not exact_case_keys:
            if len(ids) != len(tasks) or response.keys() != ids.keys():
                return dict(result, outcome="invalid_response_identity")
            for key, entry in response.items():
                task = tasks[ids[key]]
                proposal = entry["proposal"]
                if not isinstance(proposal, dict) or any(
                    proposal.get(n) != task[n] for n in ("notice_id", "official_url", "task_sha256")
                ):
                    return dict(result, outcome="invalid_response_identity")
            # Prior batches used the fixture keys. This batch followed the prompt's
            # explicit notice_id instead. Preserve the failed literal join above.
            # This subsequent one-to-one join changes no byte within any proposal.
            response = {ids[key]: entry for key, entry in response.items()}
            result["secondary_native_identity_join"] = ids
        notes = validate_proposals(engine, rules, tasks, response)
        result.update(
            reviews=notes,
            schema_valid=ratio(sum(x["schema_valid"] for x in notes.values()), len(tasks)),
            runtime_valid=ratio(sum(x["runtime_valid"] for x in notes.values()), len(tasks)),
            corroborated=ratio(
                sum(x.get("status") == "CORROBORATED" for x in notes.values()), len(tasks)
            ),
        )
        recording = {
            "schema": "chiron.scholarship-recording/1",
            "input_sha256": INPUT_SHA,
            "provenance": "host_model",
            "model": "isolated ChatGPT Work session; deployment snapshot not exposed",
            "prompt_sha256": reg["prompt_sha256"],
            "settings": {
                "arm": "D3",
                "request_sha256": request_sha,
                "registered_product": reg["registered_product"],
                "raw_output_sha256": sha(raw),
                "temperature": None,
                "seed": None,
                "reasoning_effort": None,
                "sees_rubric": False,
            },
            "usage": {
                "model_calls": 1,
                "input_tokens": None,
                "output_tokens": None,
                "cost_usd": None,
            },
            "records": {
                c["id"]: {
                    "official_url": c["official_url"],
                    "proposal": response[c["id"]]["proposal"] if c["id"] in response else None,
                }
                for c in data["cases"]
            },
        }
        record_path = scratch / "recording.json"
        record_path.write_bytes(as_bytes(recording))
        hybrid_path = scratch / "hybrid.json"
        hybrid = predict(driver, engine, datafile, hybrid_path, record_path)
        gold = frozen(goldfile, GOLD_SHA)
        result.update(
            outcome="scored_first_response"
            if exact_case_keys
            else "scored_supplementary_native_join",
            decision_score=official(team, datafile, goldfile, hybrid_path, scratch / "score.json"),
            original_product_rules_vs_hybrid=compare(rules, hybrid),
            judgement_changes=summarize(data, gold, hybrid, rules)[
                "pairwise_against_frozen_reference"
            ],
            raw_claims=sum(
                len(entry["proposal"]["claims"])
                for entry in response.values()
                if isinstance(entry["proposal"], dict)
                and isinstance(entry["proposal"].get("claims"), list)
            ),
            final_action={
                k: v.get("proposal_review") for k, v in hybrid["records"].items() if k in tasks
            },
        )
        return result


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate", required=True)
    p.add_argument("--workdir", type=Path, required=True)
    p.add_argument("--response", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    work = a.workdir.resolve()
    if work.is_relative_to(ROOT):
        raise SystemExit("Choose a scratch directory outside the repository")
    work.mkdir(exist_ok=True, parents=True)
    a.output.write_bytes(as_bytes(run(a.candidate, work, a.response)))
