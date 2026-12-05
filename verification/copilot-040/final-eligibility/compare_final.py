"""Reproduce RC1, compare the committed candidate and rehearse the public recall contract."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "real-eligibility/necessary-study"
sys.path.insert(0, str(PRIOR))
import compare  # noqa: E402
import hosted_followup  # noqa: E402


def paired(baseline, candidate, expected):
    """Both historical reports compare against the same frozen, all-review reference."""

    def indexed(arm):
        changes = arm["supplementary"]["pairwise_against_frozen_reference"]["changes"]
        return {(r["case"], r["profile"]): r for r in changes}

    old, new = indexed(baseline), indexed(candidate)
    diff = []
    for key in sorted(old.keys() | new.keys()):
        common = old[key] if key in old else new[key]
        before = old[key]["after"] if key in old else common["before"]
        after = new[key]["after"] if key in new else common["before"]
        if (
            key in old
            and key in new
            and (old[key]["gold"], old[key]["before"]) != (new[key]["gold"], new[key]["before"])
        ):
            raise ValueError("The common reference or gold changed")
        if before != after:
            diff.append(
                dict(case=key[0], profile=key[1], gold=common["gold"], rc1=before, final=after)
            )
    return {
        "corrected": sum(row["gold"] == row["final"] for row in diff),
        "regressed": sum(row["gold"] == row["rc1"] for row in diff),
        "unchanged": expected - len(diff),
        "changes": diff,
    }


def arm(report):
    selected = dict(report["arms"]["candidate"])
    selected["supplementary"] = {
        k: v
        for k, v in selected["supplementary"].items()
        if k != "pairwise_against_frozen_reference"
    }
    return selected


def run(revision, scratch):
    reg = compare.read(HERE / "registration.json")
    if compare.sha(PRIOR / "registration.json") != reg["prior_registration_sha256"]:
        raise ValueError("Frozen scoring or development registration differs")
    raw = PRIOR / "D3-raw.json"
    if compare.sha(raw) != reg["d3_raw_sha256"]:
        raise ValueError("Frozen model response differs")
    baseline = compare.report(reg["baseline"], scratch)
    verified = (json.dumps(baseline, ensure_ascii=False, indent=2) + "\n").encode()
    if hashlib.sha256(verified).hexdigest() != reg["baseline_report_sha256"]:
        raise ValueError("RC1 baseline replay differs from its archived bytes")
    target = compare.report(revision, scratch)
    bins = reg["frozen_denominators"]
    checks = target["arms"]["candidate"]["supplementary"]
    for field, key in (
        ("accuracy", "decisions"),
        ("ineligible_recall", "gold_ineligible"),
        ("eligible_missed", "gold_eligible"),
        ("all_leaf_recall_strict_path", "all_leaves"),
        ("supported_leaf_recall_strict_path", "typed_leaves"),
    ):
        if checks[field]["denominator"] != bins[key]:
            raise ValueError(f"Population changed for {field}")
    d3 = hosted_followup.run(revision, scratch, raw)
    if d3["registered_request_sha256"] != reg["d3_request_sha256"]:
        raise ValueError("Historical prompt task hash differs")
    engine = compare.checkout(scratch, revision)
    contract = json.loads(
        subprocess.check_output(
            [sys.executable, str(HERE / "recall_contract.py"), "--engine", str(engine)]
        )
    )
    notices = {}
    for key, record in target["notices"].items():
        rc1, final = baseline["notices"][key]["candidate"], record["candidate"]
        notices[key] = {
            "captured_attachment_count": record["captured_attachment_count"],
            "source_body_sha256": record["source_body_sha256"],
            "rc1_scores": rc1["scores"],
            "final_scores": final["scores"],
            "final_completeness": final["completeness"],
            "final_route": final["supplement_route"],
            "new_definitive_bases": {
                p: v
                for p, v in final["definitive_decision_basis"].items()
                if rc1["definitive_decision_basis"].get(p) != v
            },
        }
    return {
        "registration_sha256": compare.sha(HERE / "registration.json"),
        "rc1_report_sha256_reproduced": reg["baseline_report_sha256"],
        "rc1": arm(baseline),
        "final": arm(target),
        "paired_development_decisions": paired(
            baseline["arms"]["candidate"], target["arms"]["candidate"], bins["decisions"]
        ),
        "notices": notices,
        "historical_model_replay": d3,
        "synthetic_recall_contract": contract,
        "independent_evaluation": None,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--candidate", required=True)
    p.add_argument("--workdir", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    work = args.workdir.resolve()
    if work.is_relative_to(compare.ROOT):
        raise SystemExit("Choose a scratch directory outside the repository")
    work.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(run(args.candidate, work), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
