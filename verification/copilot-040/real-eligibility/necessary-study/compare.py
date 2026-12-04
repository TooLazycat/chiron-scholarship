"""Compare two frozen CHIRON products using only public development and synthetic inputs."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from measures import frozen, leaves, ratio, rule, summarize  # noqa: E402
from reproduce import BENCH, GOLD, INPUT, ROOT, STUDY, TEAM, checkout, sha  # noqa: E402


def read(path):
    return json.loads(path.read_bytes())


def execute(*args):
    return subprocess.check_output([sys.executable, *map(str, args)], text=True)


def predict(driver, engine, input_path, scratch, name):
    out = scratch / f"{name}-predictions.json"
    execute(
        driver,
        "predict",
        "--input",
        input_path,
        "--engine-root",
        engine,
        "--product-notice-identity",
        "--method",
        "rules",
        "--emit-tasks",
        "--experiment-id",
        "public-necessary-study",
        "--output",
        out,
    )
    prediction = read(out)
    if prediction["working_engine_changes"]:
        raise ValueError("The engine source changed during prediction")
    return prediction, out


def notice_trace(row, case):
    text = case["body"]
    f = row["fields"].get("required_rule", {})
    lvs = leaves(rule(f.get("value")))
    task = row["extraction_task"]
    quote = f.get("quote")
    clauses = []
    text_sha = hashlib.sha256(text.encode()).hexdigest()
    for name, field in row["fields"].items():
        if not name.startswith("section_clause_"):
            continue
        typed = [kind for _, kind, _ in leaves(rule(field.get("value"))) if kind != "unparsed"]
        if not typed:
            continue
        excerpt = field.get("quote") or ""
        clauses.append(
            {
                "name": name,
                "typed_leaf_kinds": typed,
                "quote": excerpt,
                "locator": field.get("locator"),
                "source_field_status": field.get("status"),
                "quote_url_and_hash_match": bool(excerpt)
                and excerpt in text
                and field.get("url") == case["official_url"]
                and field.get("content_sha256") == text_sha,
            }
        )
    return {
        "separately_cited_typed_rows": clauses,
        "identity_confirmed": row["identity_confirmed"],
        "collector_warnings": row["warnings"],
        "eligibility_evidence_fields": [
            k for k in row["fields"] if "eligib" in k or "required" in k or "necessary" in k
        ],
        "leaf_kind_counts": dict(Counter(kind for _, kind, _ in lvs)),
        "typed_rule_values_and_paths": [
            {"ancestors": list(path), "rule": json.loads(obj)}
            for path, kind, obj in lvs
            if kind != "unparsed"
        ],
        "required_rule_evidence": {
            "locator": f.get("locator"),
            "method": f.get("method"),
            "quote_verbatim_in_source": bool(quote and quote in text),
            "content_sha256": f.get("content_sha256"),
            "matches_capture_sha256": f.get("content_sha256")
            == hashlib.sha256(text.encode()).hexdigest(),
            "official_url_matches": f.get("url") == case["official_url"],
        },
        "completeness": task["completeness"],
        "supplement_route": task["route"],
        "supplement_action": task["next_action"],
    }


def contrast(labels, pred):
    if set(labels) != set(pred["records"]):
        raise ValueError("Contrast notices differ")
    mistakes = []
    wrong_deny = 0
    all_pairs = sum(map(len, labels.values()))
    definite_expected = sum(
        v == "INELIGIBLE" for by_profile in labels.values() for v in by_profile.values()
    )
    found = 0
    for name, by_profile in labels.items():
        actual = pred["records"][name]["decisions"]
        if set(actual) != set(by_profile):
            raise ValueError("Contrast profiles differ")
        for p, expected in by_profile.items():
            observed = actual[p]
            if expected != observed:
                mistakes.append(dict(probe=name, profile=p, expected=expected, observed=observed))
                wrong_deny += observed == "INELIGIBLE"
            else:
                found += expected == "INELIGIBLE"
    return {
        "correct": ratio(all_pairs - len(mistakes), all_pairs),
        "definite_negative_recall": ratio(found, definite_expected),
        "false_ineligible_among_non_ineligible": ratio(wrong_deny, all_pairs - definite_expected),
        "mismatches": mistakes,
    }


def report(candidate, work):
    reg = read(HERE / "registration.json")
    team = checkout(work, TEAM)
    baseline = checkout(work, reg["baseline"])
    target = checkout(work, candidate)
    driver = baseline / BENCH / "evaluate.py"
    if (
        sha(driver) != reg["predictor"]["script_sha256"]
        or sha(driver.with_name("metrics.py")) != reg["predictor"]["metrics_sha256"]
        or sha(HERE.parent / "measures.py") != reg["supplementary_scoring_sha256"]
    ):
        raise ValueError("The registered predictor or diagnostic scorer changed")
    inp, goldfile = team / STUDY / INPUT, team / STUDY / GOLD
    data = frozen(inp, reg["development_hashes"][INPUT])
    truth = frozen(goldfile, reg["development_hashes"][GOLD])
    checker = team / BENCH / "evaluate.py"
    scorer = team / STUDY / "team_metrics.py"
    for f in (checker, checker.with_name("metrics.py"), scorer):
        if sha(f) != reg["development_hashes"][f.name]:
            raise ValueError("Referee fingerprint differs")
    recording = HERE.parent / "wire-followup/D2-raw.json"
    if sha(recording) != read(HERE.parent / "wire-followup/response-receipt.json")["raw_sha256"]:
        raise ValueError("The historical model response changed")
    probe = HERE / "contrast-inputs.json"
    frozen(probe, reg["contrast_input_sha256"])
    contrast_truth = frozen(HERE / "contrast-labels.json", reg["contrast_labels_sha256"])
    out = {"registration_sha256": sha(HERE / "registration.json"), "arms": {}, "notices": {}}
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        scratch = Path(tmp)
        reference = None
        for label, engine in [("baseline", baseline), ("candidate", target)]:
            pred, path = predict(driver, engine, inp, scratch, label)
            if reference is None:
                reference = pred
            checks = summarize(data, truth, pred, reference)
            score = scratch / f"{label}-score.json"
            execute(
                checker,
                "score",
                "--input",
                inp,
                "--gold",
                goldfile,
                "--predictions",
                path,
                "--output",
                score,
            )
            official = json.loads(execute(scorer, score))
            synthetic, _ = predict(driver, engine, probe, scratch, label + "-contrast")
            arm = {
                "revision": pred["engine_revision"],
                "product_source_sha256": pred["engine_source_sha256"],
                "settings_sha256": pred["run"]["settings_sha256"],
                "native_identity": pred["task_identity"],
                "case_records_sha256": hashlib.sha256(
                    json.dumps(pred["records"], ensure_ascii=False, sort_keys=True).encode()
                ).hexdigest(),
                "historical_team_score": official,
                "supplementary": {k: v for k, v in checks.items() if k != "cases"},
                "false_ineligible_among_non_ineligible": ratio(
                    sum(
                        pred["records"][c["id"]]["decisions"][pid] == "INELIGIBLE"
                        and expected != "INELIGIBLE"
                        for c in truth["cases"]
                        for pid, expected in c["decisions"].items()
                    ),
                    sum(
                        expected != "INELIGIBLE"
                        for c in truth["cases"]
                        for expected in c["decisions"].values()
                    ),
                ),
                "developer_synthetic_contrasts": contrast(contrast_truth["decisions"], synthetic),
            }
            out["arms"][label] = arm
            basis = json.loads(execute(HERE / "decision_basis.py", engine, inp, path, recording))
            for case in data["cases"]:
                cid = case["id"]
                item = out["notices"].setdefault(
                    cid,
                    {
                        "official_url": case["official_url"],
                        "source_body_sha256": hashlib.sha256(case["body"].encode()).hexdigest(),
                        "captured_attachment_count": len(case.get("attachments", [])),
                    },
                )
                item[label] = notice_trace(pred["records"][cid], case)
                item[label]["scores"] = checks["cases"][cid]
                item[label]["definitive_decision_basis"] = basis[cid]["decisions"]
                item[label]["D2_recorded_response"] = basis[cid]["D2_replay"]
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, help="Committed product revision")
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    workdir = args.workdir.resolve()
    if workdir.is_relative_to(ROOT):
        raise SystemExit("Choose scratch outside the repository")
    workdir.mkdir(exist_ok=True, parents=True)
    result = report(args.candidate, workdir)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
