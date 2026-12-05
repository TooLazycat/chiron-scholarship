"""Rehearse the public recall-real-v1 interface using fictional profiles only."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
STUDY = ROOT / "verification/copilot-040/real-eligibility/necessary-study"
NOTICE = {"id": "synthetic-lab", "official_url": "https://example.invalid/lab"}
SCHOOL = "가상산업대학교"


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def normalize(profile, validate_context):
    """Translate declared synthetic profile fields before the custodian freezes input."""
    data = dict(profile)
    context = dict(data.pop("eligibility_context", {}))
    declarations = [
        v
        for v in (
            data.pop("institution_name", None),
            context.pop("institution_name", None),
            data.get("institution"),
        )
        if v is not None
    ]
    if declarations:
        if any(not isinstance(v, str) or not v.strip() for v in declarations):
            raise ValueError("Invalid institution declaration")
        if len(set(declarations)) != 1:
            raise ValueError("Conflicting institution declarations")
        data["institution"] = declarations[0]
    consent = data.pop("consent_fields", [])
    if {"citizenship", "disability_registered"}.intersection(data):
        raise ValueError("Declare sensitive fields within the consent-checked context")
    context = validate_context(context, consent)
    if context:
        data["eligibility_context"] = context
    return data


def run(engine):
    sys.path[:0] = [str(engine / "src"), str(engine / "benchmarks/scholarship")]
    import evaluate

    from chiron.eligibility import evaluate_rule
    from chiron.eligibility_context import private_eligibility_context

    revision = subprocess.check_output(
        ["git", "-C", str(engine), "rev-parse", "HEAD"], text=True
    ).strip()
    if subprocess.check_output(
        ["git", "-C", str(engine), "status", "--porcelain", "--", "src", "benchmarks/scholarship"]
    ):
        raise ValueError("Use a clean committed product and scorer")
    rule = {
        "operator": "all",
        "conditions": [
            {"kind": "institution_name", "value": SCHOOL},
            {"kind": "citizenship", "value": "KR"},
            {"kind": "score_100", "op": "gte", "period": "previous_term", "value": 80},
        ],
    }
    complete = {
        "institution_name": SCHOOL,
        "eligibility_context": {
            "citizenship": ["KR"],
            "score_100": {"previous_term": {"value": 80}},
        },
        "consent_fields": ["citizenship"],
    }
    score_only = dict(complete["eligibility_context"])
    score_only.pop("citizenship")
    percent = {"citizenship": ["KR"], "percentile": {"previous_term": {"value": 90}}}
    profiles = {
        "all_met": complete,
        "one_fails": complete | {"institution_name": "가상과학대학교"},
        "missing_institution": {k: v for k, v in complete.items() if k != "institution_name"},
        "missing_citizenship": {"institution_name": SCHOOL, "eligibility_context": score_only},
        "different_score_scale": complete | {"eligibility_context": percent},
    }
    forbidden = [
        complete | {"consent_fields": []},
        complete | {"consent_fields": ["disability_registered"]},
        complete | {"institution": "가상과학대학교"},
        {"citizenship": ["KR"]},
    ]
    for sample in forbidden:
        try:
            normalize(sample, private_eligibility_context)
        except ValueError:
            continue
        raise ValueError("Consent or school mismatch went undetected")
    declared = {k: normalize(v, private_eligibility_context) for k, v in profiles.items()}
    data = {
        "cases": [NOTICE | {"title": "가상 공고", "body": "모의 요강의 필수 조건을 비교한다."}],
        "synthetic_profiles": declared,
    }
    digest = hashlib.sha256(encoded(data)).hexdigest()
    labels = {
        "all_met": "ELIGIBLE",
        "one_fails": "INELIGIBLE",
        "missing_institution": "NEEDS_VERIFICATION",
        "missing_citizenship": "NEEDS_VERIFICATION",
        "different_score_scale": "NEEDS_VERIFICATION",
    }
    decisions = {"met": "ELIGIBLE", "unmet": "INELIGIBLE", "unknown": "NEEDS_VERIFICATION"}
    observed = {k: decisions[evaluate_rule(rule, v)[0]] for k, v in declared.items()}
    if observed != labels:
        raise ValueError(f"Canonical synthetic conditions changed: {observed}")
    gold = {
        "schema": "chiron.scholarship-gold/1",
        "partition": "synthetic",
        "cases": [NOTICE | {"fields": {}, "decisions": labels}],
    }

    def score(pred):
        prediction = {
            "mode": "synthetic_contract_rehearsal",
            "input_sha256": digest,
            "records": {NOTICE["id"]: {"official_url": NOTICE["official_url"], "decisions": pred}},
        }
        evaluate.verified_inputs(data, digest, prediction, gold, digest)
        return evaluate.score(prediction, gold)["rates_rc3"]["decisions"]

    positive = score(observed)
    negative = score(observed | {"all_met": "NEEDS_VERIFICATION", "one_fails": "ELIGIBLE"})
    if positive["eligible_missed"]["ratio"] != 0 or negative["eligible_missed"]["ratio"] != 1:
        raise ValueError("Positive-denominator missed rate did not change as expected")
    if negative["false_eligible"]["ratio"] != 1:
        raise ValueError("False eligibility was not detected")
    return {
        "scope": "synthetic, supplied rule only; neither extraction nor independent evaluation",
        "product_revision": revision,
        "input_sha256": digest,
        "gold_sha256": hashlib.sha256(encoded(gold)).hexdigest(),
        "predictions": observed,
        "canonical": positive,
        "injected_errors": negative,
        "rejected_invalid_profile_count": len(forbidden),
        "independent_recall": None,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--engine", type=Path, required=True)
    a = p.parse_args()
    sys.stdout.buffer.write(encoded(run(a.engine.resolve())))
