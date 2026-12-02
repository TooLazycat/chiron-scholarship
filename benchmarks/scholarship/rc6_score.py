"""Custodian-only scorer for precommitted gold and sealed RC6 validation predictions."""

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

if __package__:
    from . import evaluate, metrics, rc4_measures
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import evaluate
    import metrics
    import rc4_measures

COMPLETE = "requirements_complete"
REQUIRED_CLASSES = {"ELIGIBLE", "INELIGIBLE", "NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"}
SPAN = re.compile(r"(.+), block [1-9]\d*, chars (\d+):(\d+)")
rate = rc4_measures.rate


def validate_reference(data, gold, partition, product=None):
    if gold["partition"] != partition or metrics.unique_cases(gold) != metrics.unique_cases(data):
        raise ValueError("Custodian partition, notice IDs or official URLs differ from the lock")
    cases = {row["id"]: row for row in data["cases"]}
    classes = Counter()
    annotated = 0
    for case in gold["cases"]:
        if case["decisions"].keys() != data["synthetic_profiles"].keys():
            raise ValueError("The answer key must grade every frozen notice/profile pair")
        classes.update(case["decisions"].values())
        label = case["fields"].get(COMPLETE)
        if label is not None:
            if type(label["value"]) is not bool:
                raise ValueError("Completeness requires a JSON boolean and its source evidence")
            source = cases[case["id"]]
            url = reference_url(source, label)
            if not url or not grounded(
                captured_lines(source, url, product), label["quote"], label["locator"]
            ):
                raise ValueError(
                    "Coverage annotation must cite a captured line in the named source"
                )
            annotated += 1
    if partition == "independent" and (
        len(gold["cases"]) != 20 or REQUIRED_CLASSES.difference(classes) or not annotated
    ):
        raise ValueError(
            "The independent cohort requires 20 notices, four decision classes and annotated coverage"
        )
    return dict(classes)


def reference_url(case, field):
    if "attachment" in field:
        return next(
            (a["url"] for a in case.get("attachments", []) if a["filename"] == field["attachment"]),
            None,
        )
    return case["official_url"]


def captured_lines(case, url, product=None):
    lines = rc4_measures.document_lines(case, url, product)
    if url == case["official_url"] and "html" in case.get("content_type", ""):
        # The neutral model packet also exposes one-based line numbers in the raw HTML.
        lines += [(f"text line {i}", t) for i, t in enumerate(case["body"].splitlines(), 1)]
    return lines


def grounded(lines, quote, locator):
    """Require the quote at the stated source location; no semantic equivalence is inferred."""
    span = SPAN.fullmatch(locator)
    if span:
        origin, start, end = span.groups()
        lo, hi = int(start), int(end)
        return any(
            loc == origin and 0 <= lo < hi <= len(text) and text[lo:hi] == quote
            for loc, text in lines
        )
    return any(loc == locator and quote in text for loc, text in lines)


def source_scores(data, gold, records, product=None):
    cases = {row["id"]: row for row in data["cases"]}
    hits = Counter()
    for reference in gold["cases"]:
        case = cases[reference["id"]]
        fields = records.get(case["id"], {}).get("fields", {})
        sources = {}
        for field, label in reference["fields"].items():
            if field == COMPLETE:
                continue
            hits["applicable"] += label is not None
            result = fields.get(field, {})
            if result.get("value") is None:
                continue
            hits["returned"] += 1
            if label is None:
                continue
            url = reference_url(case, label)
            quote, loc = result.get("quote"), result.get("locator")
            if (
                not url
                or result.get("url") != url
                or (quote, loc) != (label["quote"], label["locator"])
            ):
                continue
            if url not in sources:
                sources[url] = captured_lines(case, url, product)
            hits["grounded"] += grounded(sources[url], quote, loc)
    return {
        "source_quote_locator_precision": rate(hits["grounded"], hits["returned"]),
        "source_quote_locator_coverage": rate(hits["grounded"], hits["applicable"]),
    }


def score(prediction, data, gold, product=None):
    """Missing predictions count against applicable recall, accuracy and coverage."""
    records = prediction["records"]
    for row in records.values():
        decisions = row.get("decisions", {})
        if decisions.keys() - data["synthetic_profiles"].keys() or any(
            label not in metrics.DECISIONS for label in decisions.values()
        ):
            raise ValueError("Prediction contains an undeclared profile or decision")
        if row.get(COMPLETE) is not None and type(row[COMPLETE]) is not bool:
            raise ValueError("Predicted completeness must be a boolean or null")
    previous = rc4_measures.score(prediction, data, gold, product)
    results = previous["confusion"]
    report = {}
    for label, metric in (("ELIGIBLE", "false_eligible"), ("INELIGIBLE", "false_ineligible")):
        other = [bucket for key, bucket in results.items() if key != label]
        report[metric] = rate(
            sum(b.get(label, 0) for b in other), sum(sum(b.values()) for b in other)
        )
    annotated = returned = correct = open_cases = false_closed = 0
    for reference in gold["cases"]:
        truth = reference["fields"].get(COMPLETE)
        if truth is None:
            continue
        actual = records.get(reference["id"], {}).get(COMPLETE)
        annotated += 1
        returned += actual is not None
        correct += actual is truth["value"]
        open_cases += not truth["value"]
        false_closed += actual is True and truth["value"] is False
    return {
        "decision_accuracy": previous["decision_accuracy"],
        "eligible_recall": previous["eligible_notice_profile_recall"],
        **report,
        "abstention": previous["unknown_rate"],
        "missing_decisions": previous["missing_decisions"],
        "completeness_accuracy": rate(correct, annotated),
        "completeness_provided": rate(returned, annotated),
        "completeness_annotation_coverage": rate(annotated, len(gold["cases"])),
        "false_complete": rate(false_closed, open_cases),
        **source_scores(data, gold, records, product),
        "rc4_measures": previous,
    }


def arm_status(arm, provenance, partition):
    if arm in {"A", "B"} and provenance == "product_replay":
        return "MEASURED"
    if arm == "D" and provenance == "no_supplement_requested":
        return "RULES_ONLY_NO_REQUEST"
    if arm in {"C", "D"}:
        if provenance in {"host_model", "provider_api"}:
            return "MEASURED"
        if partition == "synthetic" and provenance == "synthetic_response":
            return "SIMULATED"
    raise ValueError("Provenance is inconsistent with the arm or experiment partition")


def grade(args):
    if __package__:
        from . import rc6_gate
    else:
        import rc6_gate

    data, lock, predictions = rc6_gate.validate_run(
        args.input, args.run, args.lock_sha256, args.predictions_sha256, args.product
    )
    gold, fingerprint = evaluate.load_gold(args.gold)
    if fingerprint != lock["custodian_gold_sha256"]:
        raise ValueError("Answer key differs from its pre-prediction commitment")
    classes = validate_reference(data, gold, lock["partition"], args.product)
    arms = {}
    for arm in "ABCD":
        if arm not in predictions:
            arms[arm] = {"status": "NOT_TESTED"}
            continue
        pred = predictions[arm]
        evaluate.verified_inputs(data, lock["input_sha256"], pred, gold, lock["input_sha256"])
        receipt = args.run / f"{arm}-receipt.json"
        cost = {"model_calls": 0, "input_tokens": None, "output_tokens": None, "cost_usd": None}
        elapsed = None
        if (
            receipt.exists()
            and arm in {"C", "D"}
            and pred["provenance"] != "no_supplement_requested"
        ):
            observation = evaluate.read(receipt)
            cost = observation["usage"]
            elapsed = observation["elapsed_seconds"]
        # The legacy field scorer expects an input-mode label. Completeness is a
        # notice-level judgment, scored separately against its annotated source.
        fields = evaluate.score(dict(pred, mode=lock["partition"]), gold)["rates_rc3"]["fields"]
        fields.pop(COMPLETE, None)
        arms[arm] = {
            "field_rates": fields,
            "observed_model_usage": cost,
            "observed_model_seconds": elapsed,
            "status": arm_status(arm, pred["provenance"], lock["partition"]),
            "provenance": pred["provenance"],
            "measures": score(pred, data, gold, args.product),
        }
    return {
        "schema": "chiron.rc6-independent-score/1",
        "partition": gold["partition"],
        "release": lock.get("release", "0.3.0rc6"),
        "product_commit": rc6_gate.target_from_lock(lock),
        "lock_sha256": args.lock_sha256,
        "predictions_sha256": args.predictions_sha256,
        "gold_sha256": fingerprint,
        "input_sha256": lock["input_sha256"],
        "notice_count": len(gold["cases"]),
        "gold_decision_counts": classes,
        "arms": arms,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("input", "gold", "run", "output"):
        p.add_argument("--" + flag, required=True, type=Path)
    p.add_argument("--product", type=Path, help="Frozen source parser checkout")
    p.add_argument("--lock-sha256", required=True)
    p.add_argument("--predictions-sha256", required=True)
    args = p.parse_args()
    result = grade(args)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
