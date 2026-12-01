"""Additional rc3 diagnostics. The original exact-match series remains in evaluate.score."""

import json
from collections import Counter
from datetime import UTC, datetime

UNKNOWN = {"NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"}
DECISIONS = UNKNOWN | {"ELIGIBLE", "INELIGIBLE", "NOT_APPLICABLE"}
DATE_FIELDS = {"deadline_at", "starts_at", "payment_date", "published_at", "document_deadline"}


def canonical(value, field):
    if (
        isinstance(value, dict)
        and value.keys() == {"operator", "conditions"}
        and isinstance(value["conditions"], list)
    ):
        children = [canonical(child, field) for child in value["conditions"]]
        if value["operator"] in {"all", "any"}:
            children.sort(key=lambda node: json.dumps(node, sort_keys=True, ensure_ascii=False))
        return {"operator": value["operator"], "conditions": children}
    if field in DATE_FIELDS and isinstance(value, str) and "T" in value:
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return value
        if parsed.utcoffset() is not None:
            return parsed.astimezone(UTC).isoformat()
    return value


def leaves(tree, ancestors=()):
    if not isinstance(tree, dict):
        return Counter()
    if "kind" in tree:
        return Counter({(ancestors, json.dumps(tree, sort_keys=True, ensure_ascii=False)): 1})
    result = Counter()
    for child in tree["conditions"] if isinstance(tree.get("conditions"), list) else []:
        result.update(leaves(child, (*ancestors, tree.get("operator"))))
    return result


def count_extra(totals, key, value, wanted, predicted, same_source):
    if wanted is None:
        totals["not_applicable"] += 1
        totals["not_applicable_but_returned"] += value is not None
        return
    expected = wanted["value"]
    valid = value is not None and json.dumps(canonical(value, key), sort_keys=True) == json.dumps(
        canonical(expected, key), sort_keys=True
    )
    totals["normalized_correct"] += valid
    if same_source and predicted.get("locator") == wanted["locator"] and predicted.get("quote"):
        p, g = (" ".join(s.split()) for s in (predicted["quote"], wanted["quote"]))
        totals["quote_nested_same_location"] += bool(p and g and (p in g or g in p))
    if isinstance(expected, dict) and "operator" in expected:
        target, output = leaves(expected), leaves(value)
        totals["complex_trees_expected"] += 1
        totals["complex_trees_correct"] += valid
        totals["logical_leaves_expected"] += target.total()
        totals["logical_leaves_returned"] += output.total()
        totals["logical_leaves_matching_path"] += (target & output).total()


def unique_cases(data):
    cases = data["cases"]
    indexed = {c["id"]: c["official_url"] for c in cases}
    if len(indexed) != len(cases) or len(set(indexed.values())) != len(cases):
        raise ValueError("Duplicate notice ID or official URL in evaluation cases")
    return indexed


def validate_input(data):
    if not isinstance(data, dict) or data.keys() - {"cases", "synthetic_profiles"}:
        raise ValueError("Input may only contain captured cases and synthetic profiles")
    if not isinstance(data.get("cases"), list) or not 1 <= len(data["cases"]) <= 100:
        raise ValueError("Expected 1 to 100 captured notices")
    for case in data["cases"]:
        keys = {"id", "official_url", "title", "body"}
        if (
            not isinstance(case, dict)
            or not keys <= case.keys()
            or case.keys() - (keys | {"content_type", "attachments"})
        ):
            raise ValueError("Invalid public input or answer fields in a prediction case")
        if not all(isinstance(case[k], str) and case[k].strip() for k in keys):
            raise ValueError("Notice ID, URL, title and body must be nonempty strings")
        if not case["official_url"].startswith("https://"):
            raise ValueError("Use an HTTPS official URL")
        for item in case.get("attachments", []):
            if not isinstance(item, dict) or item.keys() != {"url", "filename", "bytes_b64"}:
                raise ValueError("Expected captured attachment bytes, URL and filename")
    profiles = data.get("synthetic_profiles", {})
    if not isinstance(profiles, dict) or not all(isinstance(p, dict) for p in profiles.values()):
        raise ValueError("Supply named synthetic profiles")
    return unique_cases(data)
