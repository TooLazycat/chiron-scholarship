"""Compare clean historical engines on pinned data and fixed archived or scripted responses."""

import argparse
import hashlib
import json
import platform
import re
import subprocess
import sys
import tempfile
from argparse import Namespace
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BENCH = ROOT / "benchmarks/scholarship"
OLD = ROOT / "verification/v030rc6/experiment"
FIRST = "a757a39939b2723dfed450c0e58ace11b700276d"
LAST = "4a309ec02f716b93a61a86dbe97a0361c30fe9fb"
CHANGE = "3d023aeee0e417c91ce6e380221fb39b6e249efb"
ABLATIONS = (
    "scope_particle",
    "exception_closure_cue",
    "restated_any",
    "list_proof",
    "revision_proof",
)
NEW_FIXTURES = {
    "new-inputs.json": "27f603a2cb60df272f7fb0d65251b2b6872628783ed7a9dd24385e2129bbc6bc",
    "new-gold.json": "435b2e90ed3c156cfda6093f65327b077ab096961175446bbd30f3f47342509d",
    "new-proposal-rules.json": "67fda8893cd297de85dacd236356a30df09896f251683dc330f6c6fc9c94b0cc",
}
METRICS = ("decision_accuracy", "eligible_recall", "false_eligible", "false_ineligible")


def read(path):
    return json.loads(path.read_bytes())


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args])


def fixed_files():
    # Include transitive grader imports. Only named synthetic panel files are opened.
    files = [
        BENCH / (name + ".py")
        for name in (
            "rc6_study",
            "rc4_measures",
            "metrics",
            "adaptive_study",
            "evaluate",
            "neutral_packet",
        )
    ] + [
        OLD / name
        for name in (
            "development.inputs.json",
            "development.gold.json",
            "structure.gold.json",
            "proposals.json",
            "hybrid.batch.json",
            "hybrid.request.json",
            "hybrid.response.json",
            "proposal-prompt.md",
        )
    ]
    for path in files:
        if path.read_bytes() != git(ROOT, "show", f"{LAST}:{path.relative_to(ROOT)}"):
            raise ValueError(f"Historical evaluation bytes changed: {path.name}")
    receipt = read(OLD / "hybrid.batch.json")
    for key, name in (
        ("request", "hybrid.request.json"),
        ("response", "hybrid.response.json"),
        ("prompt", "proposal-prompt.md"),
    ):
        if receipt[key + "_sha256"] != sha((OLD / name).read_bytes()):
            raise ValueError(f"Archived {key} receipt mismatch")
    extracted = {"new:" + k: v for k, v in read(OLD / "proposals.json").items()}
    if extracted != read(OLD / "hybrid.response.json"):
        raise ValueError("Archived response and replayed proposals differ")
    files.append(Path(__file__).resolve())
    for name, expected in NEW_FIXTURES.items():
        path = HERE / name
        if sha(path.read_bytes()) != expected:
            raise ValueError(f"Frozen development fixture changed: {name}")
        files.append(path)
    return {str(p.relative_to(ROOT)): sha(p.read_bytes()) for p in files}


def new_panel(proposals, generate):
    from adaptive_study import load_notices

    from chiron.hybrid_extraction import PROPOSAL, extraction_task, review_proposal
    from chiron.matching import eligibility
    from chiron.opportunities import OpportunityStore

    panel = read(HERE / "new-inputs.json")
    scripted = read(HERE / "new-proposal-rules.json")
    states = {"rules": {}, "hybrid": {}}
    review, fixed = {}, {}
    with tempfile.TemporaryDirectory() as temp:
        store = OpportunityStore(Path(temp))
        keys = load_notices(panel, store)
        for key, record in keys.items():
            row = store.get(record)
            task = extraction_task(row)
            if generate:
                if key in scripted and task["supplement_requested"]:
                    fixed[key] = {
                        "schema": PROPOSAL,
                        **{k: task[k] for k in ("notice_id", "official_url", "task_sha256")},
                        "claims": [
                            {k: s[k] for k in ("segment_id", "role", "program", "locator", "quote")}
                            | {"rule": {"kind": "enrollment", "value": scripted[key]}}
                            for s in task["segments"]
                        ],
                    }
                continue
            states["rules"][key] = {
                k: eligibility(row, v)["decision"] for k, v in panel["synthetic_profiles"].items()
            }
            if key in proposals:
                proposal = proposals[key]
                if task["task_sha256"] != proposal["task_sha256"]:
                    raise ValueError("Synthetic proposal belongs to a different source task")
                if task["supplement_requested"]:
                    review[key] = review_proposal(row, proposal)["status"]
                    if review[key] == "CORROBORATED":
                        receipt = store.apply_eligibility_proposal(record, proposal)
                        if receipt["status"] != "stored":
                            raise ValueError("Corroborated proposal was not stored")
                        row = store.get(record)
                else:
                    review[key] = "NOT_REQUESTED"
            states["hybrid"][key] = {
                k: eligibility(row, v)["decision"] for k, v in panel["synthetic_profiles"].items()
            }
    if generate:
        return fixed
    gold = {c["id"]: c["decisions"] for c in read(HERE / "new-gold.json")["cases"]}
    return {
        "decisions": states,
        "metrics": {ch: decision_metrics(ds, gold) for ch, ds in states.items()},
        "scripted_reviews": review,
    }


def decision_metrics(states, gold):
    if states.keys() != gold.keys() or any(states[k].keys() != gold[k].keys() for k in states):
        raise ValueError("Prediction/label sets differ")
    pairs = [(states[k][p], g) for k in gold for p, g in gold[k].items()]
    return {
        "decision_accuracy": [sum(v == g for v, g in pairs), len(pairs)],
        "eligible_recall": [
            sum(v == g == "ELIGIBLE" for v, g in pairs),
            sum(g == "ELIGIBLE" for _, g in pairs),
        ],
        **{
            "false_" + label.lower(): [
                sum(v == label != g for v, g in pairs),
                sum(g != label for _, g in pairs),
            ]
            for label in ("ELIGIBLE", "INELIGIBLE")
        },
    }


def disable_feature(name):
    """Change one parser or reviewer dependency inside this worker only."""
    from chiron import compositional_requirements as composition
    from chiron import hybrid_extraction
    from chiron.collectors import extraction

    if name == "scope_particle":
        # Revert the exact optional subject-particle addition in 3d023ae's _SCOPE.
        prefix = "열거된)(?:을|를)?"
        current = composition._SCOPE
        if current.pattern.count(prefix) != 1:
            raise ValueError("Changed scope regex")
        composition._SCOPE = re.compile(current.pattern.replace(prefix, "열거된)"), current.flags)
    elif name == "exception_closure_cue":
        # Restore the old behavior of marking every occurrence of 예외 as unresolved.
        extraction.NO_EXTRA_EXCEPTIONS = re.compile(r"(?!)")
    elif name == "restated_any":
        composition._RESTATED_ANY = re.compile(r"(?!)")
    elif name == "list_proof":
        hybrid_extraction.verify_list_scope = lambda *_: None
    elif name == "revision_proof":
        hybrid_extraction.verify_revision_scope = lambda *_: None
    else:
        raise ValueError("Unknown ablation")


def worker(engine, proposals, ablation):
    sys.path[:0] = [str(engine / "src"), str(BENCH)]
    import rc6_study

    import chiron

    if not Path(chiron.__file__).resolve().is_relative_to(engine / "src"):
        raise ValueError("Imported an unexpected product")
    if ablation:
        if git(engine, "rev-parse", "HEAD").decode().strip() != CHANGE:
            raise ValueError("Ablation requires the exact change commit")
        disable_feature(ablation)
    elif proposals is None:
        return new_panel({}, True)
    capture = rc6_study.capture(
        Namespace(
            engine=engine,
            input=OLD / "development.inputs.json",
            proposals=OLD / "proposals.json",
            packet=None,
        )
    )
    if capture["engine_uncommitted"]:
        raise ValueError("Historical engine has uncommitted source changes")
    inputs, labels, structure = (
        read(OLD / name)
        for name in ("development.inputs.json", "development.gold.json", "structure.gold.json")
    )
    historic = {
        "decisions": {},
        "metrics": {},
        "stored": [key for key, row in capture["rows"].items() if row["stored"]],
    }
    gold = {case["id"]: case["decisions"] for case in labels["cases"]}
    for channel in ("rules", "hybrid"):
        rows = {key: row[channel] for key, row in capture["rows"].items()}
        scores = rc6_study.score(inputs, labels, structure, rows)
        historic["metrics"][channel] = {
            m: [scores[m]["numerator"], scores[m]["denominator"]] for m in METRICS
        }
        historic["decisions"][channel] = {key: row["decisions"] for key, row in rows.items()}
        if historic["metrics"][channel] != decision_metrics(historic["decisions"][channel], gold):
            raise ValueError("Decision metrics disagree with the frozen historical grader")
    if ablation:
        return historic
    fresh = new_panel(read(proposals), False)
    for name, mod in sys.modules.copy().items():
        if name.startswith("chiron.") and not Path(mod.__file__).resolve().is_relative_to(
            engine / "src"
        ):
            raise ValueError(f"Product import crossed checkouts: {name}")
    return {
        "commit": capture["engine_commit"],
        "product_sha256": capture["engine_source_sha256"],
        "historical": historic,
        "fresh": fresh,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--engine", type=Path)
    cli.add_argument("--proposals", type=Path)
    cli.add_argument("--ablation", choices=ABLATIONS)
    args = cli.parse_args()
    if args.engine:
        print(
            json.dumps(
                worker(args.engine.resolve(), args.proposals, args.ablation), ensure_ascii=False
            )
        )
        return
    if not args.output or args.output.exists():
        cli.error("Supply a new --output path")
    hashes = fixed_files()
    order = [
        FIRST,
        *git(ROOT, "rev-list", "--reverse", "--topo-order", "--ancestry-path", f"{FIRST}..{LAST}")
        .decode()
        .splitlines(),
    ]
    results, records = {}, []
    with tempfile.TemporaryDirectory(prefix="chiron-eligibility-commits-") as tmp:
        checkout = Path(tmp) / "product"
        subprocess.run(
            ["git", "clone", "-q", "--no-checkout", "--shared", str(ROOT), str(checkout)],
            check=True,
        )
        git(checkout, "sparse-checkout", "set", "--cone", "src")
        command = [sys.executable, "-I", __file__, "--engine", str(checkout)]
        git(checkout, "checkout", "--quiet", "--detach", LAST)
        fixed = json.loads(subprocess.check_output(command))
        proposal_path = Path(tmp) / "scripted.json"
        proposal_path.write_text(json.dumps(fixed, ensure_ascii=False, sort_keys=True) + "\n")
        for rev in order:
            git(checkout, "checkout", "--quiet", "--detach", rev)
            result = json.loads(
                subprocess.check_output([*command, "--proposals", str(proposal_path)])
            )
            if result.pop("commit") != rev:
                raise ValueError("Wrong historical product")
            source = result.pop("product_sha256")
            fingerprint = sha(json.dumps(result, sort_keys=True).encode())
            results[fingerprint] = result
            records.append({"commit": rev, "product_sha256": source, "results": fingerprint})
        hashes["generated-scripted-responses"] = sha(proposal_path.read_bytes())
        git(checkout, "checkout", "--quiet", "--detach", CHANGE)
        full = results[next(c["results"] for c in records if c["commit"] == CHANGE)]["historical"]
        ablations = {}
        for name in ABLATIONS:
            altered = json.loads(subprocess.check_output([*command, "--ablation", name]))
            changes = []
            for ch, cases in altered["decisions"].items():
                for key, predictions in cases.items():
                    for person, prediction in predictions.items():
                        original = full["decisions"][ch][key][person]
                        if prediction != original:
                            changes.append([ch, key, person, original, prediction])
            ablations[name] = {"metrics": altered["metrics"], "changed_decisions": changes}

    report = {
        "runtime": platform.python_version(),
        "live_model_calls": 0,
        "files_sha256": hashes,
        "scripted_responses": fixed,
        "commits": records,
        "unique_results": results,
        "ablation_commit": CHANGE,
        "single_feature_ablation": ablations,
    }
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
