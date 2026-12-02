"""Verify the scope, topology, and citations of a captured official requirements list."""

import json
import re

from .core import EvidenceStatus, digest, json_text
from .eligibility import CONTEXT_GAPS, rule_gaps, validate_rule
from .notice_semantics import structured_evidence

MARKER = "requirements_coverage"
NODE_PREFIX = "requirement_node_"
CLOSURES = {"bounded_section", "publisher_statement"}
ISSUES = CONTEXT_GAPS | {
    "RULE_UNPARSED",
    "LIST_STRUCTURE_UNRESOLVED",
    "SECTION_BOUNDARY_UNCONFIRMED",
    "SOURCE_INCOMPLETE",
    "EXCEPTION_UNRESOLVED",
    "PROGRAM_SCOPE_UNCLEAR",
    "TABLE_SCOPE_UNRESOLVED",
    "ATTACHMENT_UNVERIFIED",
    "CORRECTION_UNCONFIRMED",
}
CITATION = ("path", "field", "quote", "locator", "url", "content_sha256", "program")


def _object(row):
    raw = row.get("value")
    if not isinstance(raw, str) or len(raw) > 1000:
        return {}
    try:
        decoded = json.loads(raw)
    except (ValueError, RecursionError):
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _bound(row, url, sha):
    return (
        row.get("url") == url
        and row.get("content_sha256") == sha
        and bool(row.get("quote") and row.get("locator"))
        and row.get("status") == EvidenceStatus.VERIFIED
    )


def _nodes(fields, marker, url, sha):
    count = marker.get("node_count")
    if type(count) is not int or not 1 <= count <= 50:
        return []
    keys = [f"{NODE_PREFIX}{n:02d}" for n in range(count)]
    if {k for k in fields if k.startswith(NODE_PREFIX)} != set(keys):
        return []
    nodes, signed = [], []
    expected = [("required", None, 0)]
    for key in keys:
        row = fields[key]
        if not _bound(row, url, sha) or row.get("method") != "document-requirement-node":
            return []
        node = _object(row)
        if not expected:
            return []
        path, parent, depth = expected.pop()
        children = node.get("count")
        op = node.get("op")
        if (
            node.get("path") != path
            or "parent" not in node
            or node["parent"] != parent
            or "program" not in node
            or node["program"] is not None
            or type(children) is not int
            or not isinstance(node.get("span"), str)
            or not node["span"]
            or depth > 7
        ):
            return []
        if op == "predicate":
            leaf = node.get("value")
            if children or not isinstance(leaf, dict) or "operator" in leaf:
                return []
            try:
                validate_rule(leaf)
            except (ValueError, TypeError, KeyError):
                return []
        elif op in ("any", "all", "not") and 1 <= children < count:
            if op == "not" and children != 1:
                return []
            expected.extend(
                (f"{path}.conditions[{i}]", path, depth + 1) for i in reversed(range(children))
            )
        else:
            return []
        signed.append([row["value"], row["locator"], row["quote"]])
        nodes.append(
            {k: node[k] for k in ("path", "parent", "op", "span", "count", "program")}
            | ({"value": node["value"]} if op == "predicate" else {})
            | {k: row[k] for k in ("locator", "quote", "url", "content_sha256", "status")}
            | {"field": key}
        )
    if expected or digest(json_text(signed)) != marker.get("nodes_sha256"):
        return []
    return nodes


def _matches(nodes, rule, *, reviewed):
    try:
        validate_rule(rule)
    except (ValueError, TypeError, KeyError):
        return False
    pending = [rule]
    for node in nodes:
        if not pending:
            return False
        current = pending.pop()
        if node["op"] == "predicate":
            # A single cited list item can express several predicates. Verify a
            # proposed subtree against this item's complete quote before expanding it.
            if current != node["value"]:
                if not reviewed or node["value"]["kind"] != "unparsed":
                    return False
                from .reviewed_nodes import match_leaf

                if not match_leaf(node["quote"], current):
                    return False
        else:
            if node["op"] != current.get("operator"):
                return False
            children = current["conditions"]
            if node["count"] != len(children):
                return False
            pending.extend(reversed(children))
    return not pending


def document_certificate(opportunity, rule=None):
    """Return a document-local certificate. Current source health is evaluated by the caller."""
    fields = opportunity["evidence"]
    coverage = fields.get(MARKER, {})
    rule_row = fields.get("required_rule", {})
    if not (
        coverage
        or fields.get("eligibility", {}).get("method") == "document-requirement-heading"
        or rule_row.get("method") in ("document-composed-rule", "reviewed-document-nodes")
        or any(key.startswith(NODE_PREFIX) for key in fields)
    ):
        return None
    marker = _object(coverage)
    title = fields.get("title", {})
    url = opportunity.get("official_url")
    sha = title.get("content_sha256")
    issues, nodes = set(), []
    if (
        url
        and isinstance(sha, str)
        and re.fullmatch(r"[a-f0-9]{64}", sha)
        and title.get("method") == "listing-detail-title-match"
        and _bound(title, url, sha)
        and coverage.get("method") == "document-requirement-coverage"
        and coverage.get("url") == url
        and coverage.get("content_sha256") == sha
        and coverage.get("status") in (EvidenceStatus.VERIFIED, EvidenceStatus.PARTIAL)
        and type(marker.get("version")) is int
        and marker["version"] == 1
        and opportunity.get("id")
        and marker.get("notice_id") == opportunity["id"]
        and "program" in marker
        and marker["program"] is None
    ):
        declared = marker.get("issues")
        if not isinstance(declared, list) or not all(
            isinstance(code, str) and code in ISSUES for code in declared
        ):
            issues.add("DOCUMENT_CERTIFICATE_INVALID")
        else:
            issues.update(declared)
            nodes = _nodes(fields, marker, url, sha)
    else:
        issues.add("DOCUMENT_CERTIFICATE_INVALID")
    if any(
        row.get("status") == EvidenceStatus.CONFLICT
        for key, row in fields.items()
        if key in {"title", MARKER} or key.startswith(NODE_PREFIX)
    ):
        issues.add("EVIDENCE_CONFLICT")
    if not nodes:
        issues.add("LIST_STRUCTURE_UNRESOLVED")
    closure = marker.get("close")
    if closure not in ("bounded_section", "publisher_statement") or not _bound(coverage, url, sha):
        issues.add("SECTION_BOUNDARY_UNCONFIRMED")
    closed = bool(nodes) and not (issues - {"RULE_UNPARSED"} - CONTEXT_GAPS)
    candidate = rule if rule is not None else structured_evidence(rule_row, verified=True)
    reviewed = rule is not None or rule_row.get("method") == "reviewed-document-nodes"
    matches = bool(nodes and _matches(nodes, candidate, reviewed=reviewed))
    if not matches:
        issues.add("RULE_SCOPE_UNCONFIRMED")
    else:
        issues.discard("RULE_UNPARSED")
        issues.update(rule_gaps(candidate))
    heading = fields.get("eligibility", {})
    if nodes and not (
        _bound(heading, url, sha)
        and heading.get("method") == "document-requirement-heading"
        and marker.get("start") == heading["locator"]
        and marker.get("end") == coverage.get("locator")
        and marker.get("boundary_sha256")
        == digest(
            json_text(
                [
                    heading["locator"],
                    heading["quote"],
                    coverage.get("locator"),
                    coverage.get("quote"),
                    closure,
                ]
            )
        )
    ):
        issues.add("DOCUMENT_CERTIFICATE_INVALID")
    if rule is None and nodes:
        if not _bound(rule_row, url, sha) or any(
            rule_row.get(k) != nodes[0][k] for k in ("quote", "locator")
        ):
            issues.add("DOCUMENT_CERTIFICATE_INVALID")
        if rule_row.get("method") == "reviewed-document-nodes":
            refs = [{k: n[k] for k in CITATION} for n in nodes]
            if rule_row.get("citations") != refs:
                issues.add("DOCUMENT_CERTIFICATE_INVALID")
        elif rule_row.get("method") != "document-composed-rule":
            issues.add("DOCUMENT_CERTIFICATE_INVALID")
    return {
        "schema": "chiron.requirement-coverage/1",
        "field": MARKER,
        "opportunity_id": opportunity.get("id"),
        "document_sha256": sha,
        "official_url": url,
        "program": None,
        "closure": closure if isinstance(closure, str) and closure in CLOSURES else None,
        "boundary": {k: coverage[k] for k in ("quote", "locator") if coverage.get(k)}
        if "DOCUMENT_CERTIFICATE_INVALID" not in issues
        else {},
        "nodes": nodes,
        "structure_valid": bool(nodes),
        "closed_scope": closed and "DOCUMENT_CERTIFICATE_INVALID" not in issues,
        "rule_matches": matches,
        "complete": closed and not issues,
        "status": "VERIFIED" if closed and not issues else "PARTIAL",
        "reasons": sorted(issues),
    }
