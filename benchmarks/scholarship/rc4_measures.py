"""Additional RC4 measures. Preserve the original evaluator and its historical scores."""

import base64
import inspect
import json
import sys
from collections import Counter, defaultdict

if __package__:
    from . import evaluate, metrics
else:
    import evaluate
    import metrics


def rate(numerator, denominator):
    return {
        "numerator": numerator,
        "denominator": denominator,
        "value": numerator / denominator if denominator else None,
    }


def predicate_counts(node, negated=False):
    """Compare typed atomic predicates with NOT polarity; score connective structure separately."""
    if isinstance(node, dict) and "kind" in node and "value" in node and "operator" not in node:
        return Counter({(negated, json.dumps(node, ensure_ascii=False, sort_keys=True)): 1})
    if isinstance(node, dict) and node.keys() == {"operator", "conditions"}:
        op, children = node["operator"], node["conditions"]
        if (
            op in ("all", "any", "not")
            and isinstance(children, list)
            and children
            and (op != "not" or len(children) == 1)
        ):
            counts = Counter()
            for child in children:
                counts.update(predicate_counts(child, negated ^ (op == "not")))
            return counts
    # A nonempty unusable prediction costs precision. Invalid labels are rejected by the custodian.
    return Counter({("invalid", None): 1})


def document_lines(case, predicted_url, product=None):
    """Materialize only the enclosing source for the proposed excerpt. No network or file URLs."""
    src = str((product or evaluate.ROOT).resolve() / "src")
    module = sys.modules.get("chiron")
    if (
        product is not None
        and module is not None
        and str(product.resolve() / "src/chiron") not in module.__path__
    ):
        raise ValueError("Use a fresh process for the frozen source parser")
    if sys.path[:1] != [src]:
        sys.path.insert(0, src)
    from chiron.collectors.attachments import parse_attachment
    from chiron.collectors.extraction import _Reader
    from chiron.core import ChironError

    if predicted_url == case["official_url"]:
        mime = case.get("content_type", "text/plain").split(";")[0].strip().lower()
        if mime == "text/plain":
            return [(f"text line {i}", t) for i, t in enumerate(case["body"].splitlines(), 1)]
        if mime in ("text/html", "application/xhtml+xml"):
            # Public synthetic URLs in this benchmark are owned by their fixture publisher.
            # The v0.3.1 reader predates the ownership parameter.
            kwargs = (
                {"publisher_owned": True}
                if "publisher_owned" in inspect.signature(_Reader).parameters
                else {}
            )
            reader = _Reader(None, case["title"], **kwargs)
            reader.feed(case["body"])
            reader.finish()
            return [(line.locator, line.text) for _, line in reader.lines]
        return []
    for item in case.get("attachments", []):
        if predicted_url == item["url"]:
            try:
                doc = parse_attachment(
                    base64.b64decode(item["bytes_b64"], validate=True), filename=item["filename"]
                )
            except (ChironError, ValueError, OSError):
                return []
            return [(line.locator, line.text) for line in doc.lines]
    return []


def typed(value):
    return json.dumps(metrics.canonical(value, "required_rule"), sort_keys=True)


def score(prediction, data, gold, product=None):
    cases = {case["id"]: case for case in data["cases"]}
    hits = Counter()
    confusion = defaultdict(Counter)
    model_review = Counter()
    for label in gold["cases"]:
        case = cases[label["id"]]
        record = prediction["records"].get(label["id"], {})
        fields = record.get("fields", {})
        if "proposal_review" in record:
            model_review[record["proposal_review"]] += 1
        for name, truth in label["fields"].items():
            if name not in ("eligibility", "required_rule"):
                continue
            got = fields.get(name, {})
            value = evaluate._comparable(got.get("value"))
            if name == "eligibility":
                hits["excerpt_applicable"] += truth is not None
                if value is None:
                    continue
                hits["excerpt_returned"] += 1
                lines = document_lines(case, got.get("url"), product)
                literal = (
                    isinstance(value, str)
                    and bool(value.strip())
                    and any(value in text for _, text in lines)
                )
                hits["literal_applicable"] += bool(truth and literal)
                hits["strict"] += bool(truth and value == truth["value"])
                if truth:
                    hits["location_assessed"] += 1
                    reference_url = case["official_url"]
                    if "attachment" in truth:
                        reference_url = next(
                            (
                                a["url"]
                                for a in case.get("attachments", [])
                                if a["filename"] == truth["attachment"]
                            ),
                            None,
                        )
                    quote, loc = got.get("quote"), got.get("locator")
                    hits["location_matches"] += bool(
                        literal
                        and reference_url
                        and got.get("url") == reference_url
                        and loc == truth["locator"]
                        and isinstance(quote, str)
                        and quote
                        and value in quote
                        and any(loc == pos and quote in text for pos, text in lines)
                    )
            else:
                expected = predicate_counts(truth["value"]) if truth else Counter()
                if ("invalid", None) in expected:
                    raise ValueError(
                        "Gold required_rule contains an incomplete predicate or invalid tree"
                    )
                returned = predicate_counts(value) if value is not None else Counter()
                hits["expected_atoms"] += expected.total()
                hits["returned_atoms"] += returned.total()
                hits["matched_atoms"] += (expected & returned).total()
                hits["annotated_trees"] += truth is not None
                hits["correct_trees"] += bool(truth and typed(value) == typed(truth["value"]))
        for profile, want in label["decisions"].items():
            got = record.get("decisions", {}).get(profile, "MISSING")
            confusion[want][got] += 1
            hits["decision_total"] += 1
            hits["decision_match"] += want == got
            hits["eligible_gold"] += want == "ELIGIBLE"
            hits["eligible_hit"] += want == got == "ELIGIBLE"
            noneligible = want in {"INELIGIBLE", "CONFLICTING_EVIDENCE", "NEEDS_VERIFICATION"}
            hits["scored_noneligible"] += noneligible
            hits["wrong_eligible"] += noneligible and got == "ELIGIBLE"
            hits["unknown"] += got in metrics.UNKNOWN
            hits["missing"] += got == "MISSING"
    return {
        "literal_excerpt_coverage": rate(hits["literal_applicable"], hits["excerpt_applicable"]),
        "source_locator_match": rate(hits["location_matches"], hits["location_assessed"]),
        "strict_excerpt_accuracy": rate(hits["strict"], hits["excerpt_returned"]),
        "required_predicate_recall": rate(hits["matched_atoms"], hits["expected_atoms"]),
        "required_predicate_precision": rate(hits["matched_atoms"], hits["returned_atoms"]),
        "whole_tree_accuracy": rate(hits["correct_trees"], hits["annotated_trees"]),
        "decision_accuracy": rate(hits["decision_match"], hits["decision_total"]),
        "eligible_notice_profile_recall": rate(hits["eligible_hit"], hits["eligible_gold"]),
        "incorrect_eligible_rate": rate(hits["wrong_eligible"], hits["scored_noneligible"]),
        "unknown_rate": rate(hits["unknown"], hits["decision_total"]),
        "missing_decisions": rate(hits["missing"], hits["decision_total"]),
        "confusion": dict(confusion),
        "proposal_review": dict(model_review),
    }
