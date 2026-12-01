"""Replay development notices through a pinned product and score evidence separately from decisions."""

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from time import perf_counter

if __package__:
    from . import adaptive_study, evaluate, metrics, neutral_packet, rc4_measures
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import adaptive_study
    import evaluate
    import metrics
    import neutral_packet
    import rc4_measures

RATE = rc4_measures.rate


def evidence_anchors(case, certificate, tree):
    """Convert product-issued line coordinates only after matching the exact document and span."""
    urls = {case["official_url"]: "body"} | {
        item["url"]: item["filename"] for item in case.get("attachments", [])
    }
    texts = documents(case)
    result = []
    for node in certificate.get("nodes", []):
        label = "op:" + node["op"]
        if node["op"] == "predicate":
            branch = tree
            for position in re.findall(r"\.conditions\[(\d+)\]", node["path"]):
                if not isinstance(branch, dict) or int(position) >= len(
                    branch.get("conditions", [])
                ):
                    branch = None
                    break
                branch = branch["conditions"][int(position)]
            label = branch if isinstance(branch, dict) and "kind" in branch else node["value"]
        doc = urls.get(node["url"])
        entry = {"node": label, "document": doc, "quote": node["quote"], "locator": node["locator"]}
        result.append(entry)
        raw = texts.get(doc, "")
        loc = re.fullmatch(r"(.*), block (\d+), chars (\d+):(\d+)", node["locator"])
        if not raw or hashlib.sha256(raw.encode()).hexdigest() != node["content_sha256"] or not loc:
            continue
        source_locator, _, lo, hi = loc.groups()
        witnessed = [
            txt
            for loc_text, txt in rc4_measures.document_lines(case, node["url"])
            if loc_text == source_locator and txt[int(lo) : int(hi)] == node["quote"]
        ]
        # Raw UTF-8 text and visible HTML coordinates differ. Use a unique source span after
        # independently checking the enclosing visible locator, substring offsets and version.
        if len(witnessed) == 1 and raw.count(witnessed[0]) == 1:
            start = raw.index(witnessed[0]) + int(lo)
            entry.update(start=start, end=start + len(node["quote"]))
    return result


def project(row, profiles, case):
    from chiron.hybrid_extraction import extraction_task
    from chiron.matching import eligibility

    verdicts = {name: eligibility(row, profile) for name, profile in profiles.items()}
    first = next(iter(verdicts.values()))
    task = extraction_task(row)
    complete = task["completeness"]["complete"]
    if any(verdict["completeness"]["complete"] != complete for verdict in verdicts.values()):
        raise ValueError("Coverage changed across applicant profiles")
    cert = first["completeness"].get("certificate") or {}
    return {
        "decisions": {name: answer["decision"] for name, answer in verdicts.items()},
        "tree": first.get("rule"),
        "closed": complete,
        "anchors": evidence_anchors(case, cert, first.get("rule")),
        "route": task.get("route"),
        "requested": task["supplement_requested"],
    }, task


def capture(args):
    engine = args.engine.resolve()
    sys.path.insert(0, str(engine / "src"))
    from chiron.core import ChironError
    from chiron.hybrid_extraction import review_proposal
    from chiron.opportunities import OpportunityStore

    data, fingerprint = evaluate.read_snapshot(args.input)
    neutral = neutral_packet.prepare(args.input)
    proposals = evaluate.read(args.proposals) if args.proposals else None
    packets = {}
    rows = {}
    tic = perf_counter()
    with tempfile.TemporaryDirectory(prefix="chiron-rc6-synthetic-") as folder:
        store = OpportunityStore(Path(folder))
        keys = adaptive_study.load_notices(data, store)
        by_id = {case["id"]: case for case in data["cases"]}
        for doc in neutral["notices"]:
            case = doc["id"]
            source = store.get(keys[case])
            rule, task = project(source, data["synthetic_profiles"], by_id[case])
            after, review, details, stored = rule, None, None, False
            if task["supplement_requested"]:
                packets[case] = {
                    "notice": doc,
                    "task": {k: v for k, v in task.items() if k != "output_schema"},
                }
                if proposals is not None:
                    proposal = proposals[case]
                    if proposal.get("task_sha256") != task["task_sha256"]:
                        raise ValueError("Proposal does not belong to the current public task")
                    try:
                        details = review_proposal(source, proposal)
                        review = details["status"]
                        if review == "CORROBORATED":
                            receipt = store.apply_eligibility_proposal(keys[case], proposal)
                            stored = receipt["status"] in {"stored", "already_stored"}
                            if not stored:
                                raise ValueError("Corroborated review was not applied")
                    except ChironError as exc:
                        review = exc.code
                    after, _ = project(
                        store.get(keys[case]), data["synthetic_profiles"], by_id[case]
                    )
            rows[case] = {
                "rules": rule,
                "hybrid": after,
                "review": review,
                "review_details": details,
                "stored": stored,
            }
    if proposals is not None and proposals.keys() != packets.keys():
        raise ValueError("Proposal keys must match all and only the product's requests")
    measured = perf_counter() - tic
    if args.packet:
        adaptive_study.save(args.packet, packets)
    return {
        "input_sha256": fingerprint,
        "engine_commit": subprocess.check_output(
            ["git", "-C", engine, "rev-parse", "HEAD"], text=True
        ).strip(),
        "engine_source_sha256": adaptive_study.source_digest(engine),
        "engine_uncommitted": bool(
            subprocess.check_output(
                ["git", "-C", engine, "status", "--porcelain", "--", "src/chiron"]
            ).strip()
        ),
        "proposals_sha256": evaluate.sha(args.proposals) if args.proposals else None,
        "elapsed_seconds": round(measured, 6),
        "rows": rows,
    }


def documents(case):
    docs = {"body": case["body"]}
    for att in case.get("attachments", []):
        docs[att["filename"]] = base64.b64decode(att["bytes_b64"], validate=True).decode()
    return docs


def normalized_node(node):
    return json.dumps(metrics.canonical(node, "required_rule"), sort_keys=True)


def leaf_set(tree):
    return Counter(leaf for (_, leaf), count in metrics.leaves(tree).items() for _ in range(count))


def shape(tree):
    if not isinstance(tree, dict):
        return None
    if "kind" in tree:
        return tree["kind"]
    children = [shape(n) for n in tree.get("conditions", [])]
    return [tree.get("operator"), sorted(children, key=repr)]


def hits_span(predicted, expected, docs):
    if (
        predicted.get("document") != expected["document"]
        or predicted.get("node") != expected["node"]
    ):
        return False
    text = docs[expected["document"]]
    start, end = predicted.get("start"), predicted.get("end")
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
        return False
    if predicted.get("quote") != text[start:end]:
        return False
    # The supplied source coordinates must intersect the annotated phrase, with one
    # bounded quote contained in the other. A single whole-document citation is insufficient.
    narrow = start >= expected["start"] and end <= expected["end"]
    broad = (
        start <= expected["start"]
        and end >= expected["end"]
        and end - start <= len(expected["quote"]) + 16
    )
    return narrow or broad


def score(inputs, labels, annotations, rows):
    counts = Counter()
    cases = {case["id"]: case for case in inputs["cases"]}
    if set(cases) != set(rows) or set(cases) != {case["id"] for case in labels["cases"]}:
        raise ValueError("Notice sets differ")
    for gold in labels["cases"]:
        key = gold["id"]
        item = rows[key]
        meta = annotations["cases"][key]
        if gold["decisions"].keys() != item["decisions"].keys():
            raise ValueError("Profile sets differ")
        for person, correct in gold["decisions"].items():
            verdict = item["decisions"][person]
            if verdict not in metrics.DECISIONS:
                raise ValueError("Unknown decision")
            counts["decisions"] += 1
            counts["right"] += verdict == correct
            for label in ("ELIGIBLE", "INELIGIBLE"):
                counts[label] += correct == label
                counts[label + "_right"] += correct == label and verdict == correct
                counts[label + "_wrong"] += correct != label and verdict == label
            counts["resolvable_deferral"] += (
                correct in {"ELIGIBLE", "INELIGIBLE"} and verdict == "NEEDS_VERIFICATION"
            )
        counts["closed_right"] += item["closed"] == meta["closed"]
        if item.get("requested") is not None:
            counts["routing"] += 1
            counts["requested"] += item["requested"]
            if meta["review_reference"] == "external":
                counts["external"] += 1
                counts["external_requested"] += item["requested"]
        reference = meta["tree"]
        if reference is None:
            continue
        counts["tree_total"] += 1
        tree = item["tree"]
        counts["tree_right"] += normalized_node(tree) == normalized_node(reference)
        counts["structure_right"] += shape(tree) == shape(reference)
        x, y = leaf_set(tree), leaf_set(reference)
        counts["leaf_right"] += (x & y).total()
        counts["leaf_returned"] += x.total()
        counts["leaf_total"] += y.total()
        raw = documents(cases[key])
        anchors = item.get("anchors", [])
        expected = meta["anchors"]
        counts["anchors_returned"] += len(anchors)
        counts["anchors_total"] += len(expected)
        # One-to-one matching prevents duplicate predictions inflating positional precision.
        free = set(range(len(anchors)))
        for target in expected:
            for ix in sorted(free):
                if hits_span(anchors[ix], target, raw):
                    counts["anchor_right"] += 1
                    free.remove(ix)
                    break
    n = counts["decisions"]
    return {
        "decision_accuracy": RATE(counts["right"], n),
        "eligible_recall": RATE(counts["ELIGIBLE_right"], counts["ELIGIBLE"]),
        "false_eligible": RATE(counts["ELIGIBLE_wrong"], n - counts["ELIGIBLE"]),
        "false_ineligible": RATE(counts["INELIGIBLE_wrong"], n - counts["INELIGIBLE"]),
        "resolvable_deferral": RATE(
            counts["resolvable_deferral"], counts["ELIGIBLE"] + counts["INELIGIBLE"]
        ),
        "closed_accuracy": RATE(counts["closed_right"], len(rows)),
        "tree_accuracy": RATE(counts["tree_right"], counts["tree_total"]),
        "logical_scope_accuracy": RATE(counts["structure_right"], counts["tree_total"]),
        "leaf_precision": RATE(counts["leaf_right"], counts["leaf_returned"]),
        "leaf_recall": RATE(counts["leaf_right"], counts["leaf_total"]),
        "node_location_precision": RATE(counts["anchor_right"], counts["anchors_returned"]),
        "node_location_recall": RATE(counts["anchor_right"], counts["anchors_total"]),
        "requests_per_notice": RATE(counts["requested"], counts["routing"]),
        "requests_for_absent_external_material": RATE(
            counts["external_requested"], counts["external"]
        ),
    }


def review_measures(after, labels, proposals_path):
    """Contrast the meaning of a scoped model claim with the product's storage decision."""
    proposals = evaluate.read(proposals_path)
    if evaluate.sha(proposals_path) != after["proposals_sha256"]:
        raise ValueError("Capture and adjudicated proposal bytes differ")
    claims = {
        (key, claim["segment_id"]): claim["rule"]
        for key, proposal in proposals.items()
        for claim in proposal["claims"]
    }
    adjudicated = {(r["case"], r["segment_id"]): r for r in labels["claims"]}
    if len(adjudicated) != len(labels["claims"]) or set(adjudicated) != set(claims):
        raise ValueError("Adjudication does not cover the recorded proposal units")
    totals, stored, corroborated = Counter(), Counter(), Counter()
    for unit, item in adjudicated.items():
        if claims[unit] != item["claim"]:
            raise ValueError("Adjudicated meaning differs from the recorded claim")
        label = item["label"]
        if label not in {"MEANING_SUPPORTED", "MEANING_INCORRECT", "APPROPRIATE_ABSTENTION"}:
            raise ValueError("Unknown proposal adjudication")
        totals[label] += 1
        notice = after["rows"][unit[0]]
        individual = {r["segment_id"]: r["status"] for r in notice["review_details"]["claims"]}
        corroborated[label] += individual[unit[1]] == "CORROBORATED"
        stored[label] += notice["stored"]
    right, wrong = "MEANING_SUPPORTED", "MEANING_INCORRECT"
    return {
        "supported_meanings_not_corroborated": RATE(
            totals[right] - corroborated[right], totals[right]
        ),
        "incorrect_meanings_corroborated": RATE(corroborated[wrong], totals[wrong]),
        "supported_meanings_not_stored": RATE(totals[right] - stored[right], totals[right]),
        "incorrect_meanings_stored": RATE(stored[wrong], totals[wrong]),
        "appropriate_abstentions": totals["APPROPRIATE_ABSTENTION"],
        "source": "Retrospective claim review; production authority to store is a separate question.",
    }


def compare(args):
    freeze = evaluate.read(args.freeze)
    for path in (args.input, args.gold, args.structure):
        if freeze["files"].get(path.name) != evaluate.sha(path):
            raise ValueError("Frozen evaluation data changed")
    inputs, inputs_sha = evaluate.read_snapshot(args.input)
    gold = evaluate.read(args.gold)
    if gold["partition"] != "synthetic":
        raise ValueError("Synthetic development gold only")
    annotations = evaluate.read(args.structure)
    before, after = map(evaluate.read, (args.baseline, args.candidate))
    if any(x["input_sha256"] != inputs_sha for x in (before, after)):
        raise ValueError("Incomparable engine inputs")
    if not after["proposals_sha256"] and any(
        x["rules"]["requested"] for x in after["rows"].values()
    ):
        raise ValueError("Missing actual model responses for the candidate's requested tasks")
    arms = {
        label: {k: v[variant] for k, v in record["rows"].items()}
        for label, record, variant in (
            ("rc5_rules", before, "rules"),
            ("rc6_rules", after, "rules"),
            ("rc6_hybrid", after, "hybrid"),
        )
    }
    model = evaluate.read(args.model)
    receipt = evaluate.read(args.model_receipt)
    if receipt["input_sha256"] != inputs_sha or receipt["response_sha256"] != evaluate.sha(
        args.model
    ):
        raise ValueError("Model input or recorded response mismatch")
    if any(model[c["id"]]["official_url"] != c["official_url"] for c in inputs["cases"]):
        raise ValueError("Model predictions refer to another notice")
    arms["work_model_only"] = model
    result = {k: score(inputs, gold, annotations, v) for k, v in arms.items()}
    changed = []
    for item in gold["cases"]:
        k = item["id"]
        for person, y in item["decisions"].items():
            a, b = (arms[m][k]["decisions"][person] for m in ("rc6_rules", "rc6_hybrid"))
            if a != b:
                changed.append({"case": k, "profile": person, "before": a, "after": b, "gold": y})
    return {
        "input_sha256": inputs_sha,
        "gold_sha256": evaluate.sha(args.gold),
        "reference_structure_sha256": evaluate.sha(args.structure),
        "arms": result,
        "review_changed": changed,
        "individual_model_claims": review_measures(
            after, evaluate.read(args.adjudication), args.proposals
        ),
        "routing": dict(Counter(row["rules"]["route"] for row in after["rows"].values())),
        "corrected_by_review": sum(r["after"] == r["gold"] for r in changed),
        "worsened_by_review": sum(r["before"] == r["gold"] for r in changed),
    }


def regression(args):
    """Rescore the preserved rc5 adjudication without adding post-hoc tree labels."""
    gold = evaluate.read(args.gold)
    inputs, digest = evaluate.read_snapshot(args.input)
    before, after = (evaluate.read(p) for p in (args.baseline, args.candidate))
    model = evaluate.read(args.model)
    receipt = evaluate.read(args.model_receipt)
    if gold["partition"] != "synthetic" or any(
        record["input_sha256"] != digest for record in (before, after, receipt)
    ):
        raise ValueError("Original development input mismatch")
    if model != receipt["records"]:
        raise ValueError("Historical model response changed")
    if not after["proposals_sha256"] and any(
        row["rules"]["requested"] for row in after["rows"].values()
    ):
        raise ValueError("Missing requested hybrid recordings")
    arms = {
        "rc5_rules": {k: row["rules"] for k, row in before["rows"].items()},
        "rc6_rules": {k: row["rules"] for k, row in after["rows"].items()},
        "rc6_hybrid": {k: row["hybrid"] for k, row in after["rows"].items()},
        "historical_work_model_only": model,
    }
    expected = {case["id"]: case["decisions"] for case in gold["cases"]}
    urls = {case["id"]: case["official_url"] for case in inputs["cases"]}
    if any(model[k]["official_url"] != urls[k] for k in expected):
        raise ValueError("Historical model notice mismatch")
    result = {}
    for arm, projection in arms.items():
        if set(projection) != set(expected):
            raise ValueError("Original notice sets differ")
        units = []
        for key, decisions in expected.items():
            prediction = projection[key]["decisions"]
            if (
                set(decisions) != set(prediction)
                or not set(prediction.values()) <= metrics.DECISIONS
            ):
                raise ValueError("Original profile sets or decision values differ")
            units.extend((key, name, y, prediction[name]) for name, y in decisions.items())
        eligible = sum(y == "ELIGIBLE" for _, _, y, _ in units)
        ineligible = sum(y == "INELIGIBLE" for _, _, y, _ in units)
        result[arm] = {
            "decision_accuracy": RATE(sum(y == out for _, _, y, out in units), len(units)),
            "eligible_recall": RATE(
                sum(y == out == "ELIGIBLE" for _, _, y, out in units), eligible
            ),
            "false_eligible": RATE(
                sum(y != out == "ELIGIBLE" for _, _, y, out in units), len(units) - eligible
            ),
            "false_ineligible": RATE(
                sum(y != out == "INELIGIBLE" for _, _, y, out in units), len(units) - ineligible
            ),
            "differences": [
                {"case": key, "profile": name, "expected": y, "observed": out}
                for key, name, y, out in units
                if y != out
            ],
        }
    return {"input_sha256": digest, "gold_sha256": evaluate.sha(args.gold), "arms": result}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    s = p.add_subparsers(dest="command", required=True)
    c = s.add_parser("capture")
    c.add_argument("--engine", type=Path, required=True)
    c.add_argument("--proposals", type=Path)
    c.add_argument("--packet", type=Path)
    g = s.add_parser("compare")
    for opt in (
        "gold",
        "structure",
        "freeze",
        "baseline",
        "candidate",
        "model",
        "adjudication",
        "proposals",
    ):
        g.add_argument("--" + opt, type=Path, required=True)
    g.add_argument("--model-receipt", type=Path, required=True)
    original = s.add_parser("regression")
    for opt in ("gold", "baseline", "candidate", "model", "model-receipt"):
        original.add_argument("--" + opt, type=Path, required=True)
    for sub in (c, g, original):
        sub.add_argument("--input", type=Path, required=True)
        sub.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    action = {"capture": capture, "compare": compare, "regression": regression}[args.command]
    adaptive_study.save(args.output, action(args))


if __name__ == "__main__":
    main()
