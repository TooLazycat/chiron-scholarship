"""Additional diagnostics for the fixed development captures; preserves the team's exact score."""

import argparse
import collections
import hashlib
import json
import re
from datetime import date, datetime
from pathlib import Path

INPUT_SHA = "b32ce722acdc370ba00c85d37d854b9792e5b37540eb1ad10a02bcfda8105019"
GOLD_SHA = "0a957f257b4cdaca11cf1915cb82acf368018c4688a51bb125d102cab883a83e"
CUTOFF = date(2026, 12, 4)


def frozen(path, required):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != required:
        raise ValueError("Only the fixed team development inputs and labels may be scored")
    return json.loads(raw)


def rule(tree):
    if isinstance(tree, str):
        try:
            tree = json.loads(tree)
        except ValueError:
            return {}
    return tree if isinstance(tree, dict) else {}


def leaves(obj, ancestors=()):
    if "kind" in obj:
        return [(ancestors, obj["kind"], json.dumps(obj, ensure_ascii=False, sort_keys=True))]
    return [
        v
        for child in obj.get("conditions", [])
        if isinstance(child, dict)
        for v in leaves(child, (*ancestors, obj.get("operator")))
    ]


def ratio(n, d):
    return {"numerator": n, "denominator": d, "rate": round(n / d, 4) if d else None}


def summarize(inputs, gold, pred, old):
    if (
        pred["records"].keys() != {c["id"] for c in inputs["cases"]}
        or pred.get("input_sha256") != INPUT_SHA
    ):
        raise ValueError("Missing notice or different input hash")
    if old["records"].keys() != pred["records"].keys() or old["input_sha256"] != INPUT_SHA:
        raise ValueError("Incomparable baseline")
    input_by = {c["id"]: c for c in inputs["cases"]}
    leaves_count = collections.Counter()
    cases = {}
    score = collections.Counter()
    classes = collections.Counter()
    changes = []
    exact_evidence = collections.Counter()
    notices = collections.Counter()
    expected_by_kind = collections.Counter()
    recognized_by_kind = collections.Counter()
    for case in gold["cases"]:
        cid = case["id"]
        obs = pred["records"][cid]
        prior = old["records"][cid]
        base = input_by[cid]
        notices["total"] += 1
        if (
            obs["official_url"] != base["official_url"]
            or prior["official_url"] != base["official_url"]
        ):
            raise ValueError("Case ID now maps to a different notice")
        rules_field = obs.get("fields", {}).get("required_rule", {})
        wanted = case["fields"]["required_rule"]
        target = collections.Counter(leaves(rule(wanted["value"])))
        output = collections.Counter(leaves(rule(rules_field.get("value"))))
        matched = output & target
        exw = sum(target.values())
        hit = sum(matched.values())
        for (_, kind, _), n in target.items():
            expected_by_kind[kind] += n
        for (_, kind, _), n in matched.items():
            recognized_by_kind[kind] += n
        full_scope = 0
        if (
            target
            and target == output
            and obs.get("fields", {}).get("requirements_complete", {}).get("value")
            in {True, "true"}
        ):
            full_scope = 1
        notices["complete_leaf_multiset_and_marker"] += full_scope
        unparsed = sum(n for (_, k, _), n in target.items() if k == "unparsed")
        knownhit = sum(n for (_, k, _), n in matched.items() if k != "unparsed")
        no_path = collections.Counter()
        actual_no_path = collections.Counter()
        for (_, k, v), n in target.items():
            if k != "unparsed":
                no_path[k, v] += n
        for (_, k, v), n in output.items():
            if k != "unparsed":
                actual_no_path[k, v] += n
        anywhere = (no_path & actual_no_path).total()
        leaves_count.update(
            {
                "expected": exw,
                "unparsed": unparsed,
                "matched": hit,
                "known_matched": knownhit,
                "known_any_path": anywhere,
                "returned": output.total(),
            }
        )
        decisions = case["decisions"]
        decision_map = obs["decisions"]
        if set(decision_map) != set(decisions) or len(decisions) != 7:
            raise ValueError("Incomplete decision panel")
        for profile, expect in decisions.items():
            actual = decision_map[profile]
            before = prior["decisions"][profile]
            score.update(
                {
                    "pairs": 1,
                    "correct": actual == expect,
                    "eligible_gold": expect == "ELIGIBLE",
                    "eligible_missing": expect == "ELIGIBLE" and actual != expect,
                    "ineligible_gold": expect == "INELIGIBLE",
                    "ineligible_detected": actual == expect == "INELIGIBLE",
                    "eligible_released": actual == "ELIGIBLE",
                    "false_eligible": actual == "ELIGIBLE" and expect != "ELIGIBLE",
                    "abstentions": actual in {"NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"},
                    "known_and_correct": actual in ("ELIGIBLE", "INELIGIBLE") and actual == expect,
                    "known": actual in ("ELIGIBLE", "INELIGIBLE"),
                    "became_correct": actual == expect and before != expect,
                    "became_incorrect": actual != expect and before == expect,
                }
            )
            classes[expect + " -> " + str(actual)] += 1
            if actual != before:
                changes.append(
                    {
                        "case": cid,
                        "profile": profile,
                        "gold": expect,
                        "before": before,
                        "after": actual,
                    }
                )
        for key, expected in case["fields"].items():
            if not expected:
                continue
            f = obs.get("fields", {}).get(key, {})
            if f.get("value") is None:
                continue
            q = f.get("quote")
            literal = isinstance(q, str) and bool(q) and q in base["body"]
            same_source = f.get("url") == case["official_url"]
            exact_evidence.update(
                {
                    "applicable_returned": 1,
                    "source_url": same_source,
                    "literal_quote": literal and same_source,
                    "gold_exact_quote_locator": same_source
                    and q == expected.get("quote")
                    and f.get("locator") == expected.get("locator"),
                }
            )
        deadline = case["fields"].get("deadline_at")
        passed = bool(deadline and datetime.fromisoformat(deadline["value"]).date() < CUTOFF)
        notices["expired_at_cutoff"] += passed
        attachment_bytes = len(base.get("attachments", []))
        notices["included_attachments"] += attachment_bytes
        cases[cid] = {
            "gold_leaves": exw,
            "gold_unparsed": unparsed,
            "matched_with_logical_path": hit,
            "known_exact_any_path": anywhere,
            "eligible_profile_count": sum(v == "ELIGIBLE" for v in decisions.values()),
            "predicted_correct": sum(v == decision_map[k] for k, v in decisions.items()),
            "deadline_in_archived_gold": deadline and deadline["value"],
            "deadline_before_2026_12_04": passed,
            "input_attachment_count": attachment_bytes,
            "body_mentions_attachment_or_appendix": bool(
                re.search(r"첨부|붙임|별첨", base["body"])
            ),
        }
    total = leaves_count["expected"]
    known = total - leaves_count["unparsed"]
    return {
        "accuracy": ratio(score["correct"], score["pairs"]),
        "unparsed_gold_leaves": leaves_count["unparsed"],
        "all_leaf_recall_strict_path": ratio(leaves_count["matched"], total),
        "supported_leaf_recall_strict_path": ratio(leaves_count["known_matched"], known),
        "supported_leaf_recall_ignoring_operator_path": ratio(
            leaves_count["known_any_path"], known
        ),
        "eligible_missed": ratio(score["eligible_missing"], score["eligible_gold"]),
        "false_eligible_all_noneligible": ratio(
            score["false_eligible"], score["pairs"] - score["eligible_gold"]
        ),
        "ineligible_recall": ratio(score["ineligible_detected"], score["ineligible_gold"]),
        "decision_coverage": ratio(score["known"], score["pairs"]),
        "accuracy_within_definitive_decisions": ratio(score["known_and_correct"], score["known"]),
        "gold_leaf_kinds": dict(expected_by_kind),
        "exact_match_by_kind": dict(recognized_by_kind),
        "source_checks": dict(exact_evidence),
        "notice_scope": dict(notices),
        "confusion": dict(classes),
        "pairwise_against_frozen_reference": {
            "improved": score["became_correct"],
            "regressed": score["became_incorrect"],
            "unchanged_decisions": score["pairs"] - len(changes),
            "changes": changes,
        },
        "cases": cases,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for key in ("input", "gold", "predictions", "reference"):
        p.add_argument("--" + key, type=Path, required=True)
    a = p.parse_args()
    result = summarize(
        frozen(a.input, INPUT_SHA),
        frozen(a.gold, GOLD_SHA),
        json.loads(a.predictions.read_bytes()),
        json.loads(a.reference.read_bytes()),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
