"""연구용 거절 증명. 공식 문서의 논리 구조와 비교한 사실의 경로를 함께 반환한다."""

import re
from datetime import datetime

from .compositional_requirements import NO_EXTRA_EXCEPTIONS, stated_group
from .core import KST, EvidenceStatus, Health, canonical_url, digest, iso, json_text
from .eligibility import CONTEXT_GAPS, check_condition, condition_conflicts, rule_gaps
from .qualifications import effective_status, qualification_condition
from .reviewed_nodes import list_item_text, match_leaf
from .section_requirements import explicit_document_requirement

POLICY = "publisher_proof"
SCHEMA = "chiron.rejection-proof/1"
# A free-form title may itself grant an alternative. Only whole, administrative
# titles have a closed interpretation in this research policy.
_ADMIN_TITLE = re.compile(
    r"(?:장학금|장학생|학자금|등록금)(?:\s*(?:지원|신청|선발|모집))*(?:\s*(?:공고|안내))?"
)


def _full_text(fields, certificate):
    """각 원문 행을 복원하여 발행 문서 전체 바이트의 SHA-256과 대조한다."""
    lines = {1: fields["title"].get("quote")}
    if lines[1] != fields["title"].get("value"):
        return False
    for row in (fields["eligibility"], *certificate["nodes"], certificate["boundary"]):
        quote = row.get("quote", "")
        match = re.fullmatch(
            r"text line ([1-9]\d{0,3}), block \d+, chars 0:(\d+)", row.get("locator", "")
        )
        if not match or "\n" in quote or int(match[2]) != len(quote):
            return False
        if lines.setdefault(int(match[1]), quote) != quote:
            return False
    if len(lines) != max(lines):
        return False
    # Including optional final newline covers ordinary LF and CRLF files.
    # Extra content, HTML selection, omitted footnotes and truncated material
    # cannot match the original digest.
    for newline in ("\n", "\r\n"):
        body = newline.join(lines[i] for i in range(1, len(lines) + 1))
        if any(digest(raw) == certificate["document_sha256"] for raw in (body, body + newline)):
            return True
    return False


def _scope_bound(opportunity, coverage):
    fields = opportunity["evidence"]
    cert = coverage.get("certificate") or {}
    title = fields.get("title") or {}
    freshness = opportunity.get("freshness") or {}
    source = (freshness.get("qualification_sources") or {}).get("required_rule")
    scan = (freshness.get("latest_source_scans") or {}).get(source) or {}
    boundary = (cert.get("boundary") or {}).get("quote")
    if not (
        cert.get("closed_scope")
        and cert.get("rule_matches")
        and cert.get("closure") == "publisher_statement"
        and isinstance(boundary, str)
        and NO_EXTRA_EXCEPTIONS.fullmatch(boundary.strip())
        and isinstance(title.get("value"), str)
        and title["value"]
        and iso(title.get("observed_at"), None)
        and scan.get("status") == Health.WORKING
        and not scan.get("failure_code")
        and iso(scan.get("checked_at"), None) == iso(title.get("observed_at"), None)
        and cert.get("official_url")
        and title.get("value") == opportunity.get("title")
        and _full_text(fields, cert)
        and _ADMIN_TITLE.fullmatch(title["value"].strip())
        and opportunity["id"] == digest(canonical_url(cert["official_url"]))[:32]
        and not (opportunity.get("notice_analysis") or {}).get("tracks")
        and not freshness.get("legacy_fixture_conflict")
    ):
        return False
    allowed = CONTEXT_GAPS | {"SOURCE_INCOMPLETE", "RULE_UNPARSED"}
    if set(coverage["reasons"]) - allowed or set(
        coverage["reason_fields"].get("SOURCE_INCOMPLETE", ())
    ) - {"eligibility"}:
        return False
    for key, row in fields.items():
        if (row.get("value") or row.get("status") == EvidenceStatus.CONFLICT) and (
            key.startswith(("attachment_", "application_scope_"))
            or "_alternative_" in key
            or key in {"detail_table_review", "overlap_policy", "exception_conditions"}
            or row.get("status") == EvidenceStatus.CONFLICT
            or (key in coverage["evidence_fields"] and row.get("review_reason"))
        ):
            return False
    return True


def _current_record(row, day, snapshot):
    timestamp = iso(row.get("updated_at"), None)
    return (
        isinstance(row.get("id"), str)
        and row["id"]
        and type(row.get("version")) is int
        and row["version"] > 0
        and timestamp
        and datetime.fromisoformat(timestamp) <= snapshot
        and row.get("valid_from")
        and row.get("valid_until")
        and row["valid_from"] <= day <= row["valid_until"]
        and (not row.get("evidence_fact") or row.get("evidence_current") is True)
        and effective_status(row, day) == "confirmed"
    )


def _fact_reference(node, profile, wanted, snapshot):
    # The query clock cannot date a flat profile. The qualification and its
    # independently scoped academic period must be valid at the source snapshot.
    day = snapshot.astimezone(KST).date().isoformat()
    kind = node["kind"]
    if profile.get("qualification_as_of") != day or kind not in {
        "enrollment",
        "gpa",
        "credits",
        "aid_bracket",
    }:
        return None
    records = profile.get("qualification_records", [])
    if len({row.get("id") for row in records}) != len(records):
        return None
    records = [r for r in records if _current_record(r, day, snapshot)]
    period_fact = {}
    distinct = {"enrolled", "leave", "graduated"}
    if kind == "enrollment":
        periods = [r for r in records if r["kind"] == "academic_term"]
        terms = {r["details"].get("term") for r in periods}
        if node["value"] not in distinct or len(terms) != 1:
            return None
        term = terms.pop()
        if not isinstance(term, str) or term[:4] != day[:4]:
            return None
        period_fact["period_reference"] = {
            "id_sha256": digest(periods[0]["id"]),
            "version": periods[0]["version"],
        }
    else:
        term = node.get("term")
        if not term or term[:4] > day[:4] or rule_gaps(node):
            return None
    for row in records:
        if row["kind"] != kind or row["details"].get("term") != term:
            continue
        if kind == "enrollment" and row["details"].get("value") not in distinct:
            continue
        if (
            qualification_condition(
                node, {"qualification_records": [row], "qualification_as_of": day}
            )
            == wanted
        ):
            return {
                "kind": kind,
                "source": "qualification_records",
                "evidence_level": "self_declared",
                "id_sha256": digest(row["id"]),
                "version": row["version"],
                "as_of": day,
                "updated_at": iso(row["updated_at"], None),
                "term": term,
                **({"period": node["period"]} if "period" in node else {}),
                **period_fact,
            }
    return None


def rejection_proof(opportunity, profile, coverage, verdict, *, clock):
    """Return a sufficient witness for falsity, or None if any path can reverse it."""
    if (
        not isinstance(clock, datetime)
        or clock.utcoffset() is None
        or not _scope_bound(opportunity, coverage)
    ):
        return None
    cert = coverage["certificate"]
    nodes = {n["path"]: n for n in cert["nodes"]}
    rule = verdict["rule"]
    if (
        verdict["rule_source_field"] != "required_rule"
        or opportunity["evidence"]["required_rule"].get("method") != "document-composed-rule"
        or verdict.get("scope_review")
    ):
        return None
    # Unknown semantics may hide an exemption for a sibling. A standalone
    # document requirement has positive, bounded meaning and can stay unknown.
    deferred = []
    atoms = []
    for path, n in nodes.items():
        if n["op"] != "predicate":
            operator, count = stated_group(list_item_text(n["quote"]))
            if operator == "none":
                if n["op"] == "not":
                    child = nodes[f"{path}.conditions[0]"]
                    observed = child["count"] if child["op"] == "any" else 1
                    if count != observed:
                        return None
                    continue
                parent = nodes.get(n["parent"]) or {}
                if parent.get("op") != "not" or parent.get("span") != n["span"]:
                    return None
                operator = "any"
            if operator != n["op"] or count != n["count"]:
                return None
        else:
            leaf = n["value"]
            atoms.append(leaf)
            if leaf["kind"] == "unparsed":
                if not explicit_document_requirement(list_item_text(n["quote"])):
                    return None
                deferred.append(path)
            elif not match_leaf(n["quote"], leaf) or condition_conflicts(leaf, profile):
                return None
    if any(legacy not in atoms for legacy in opportunity.get("requirements", [])):
        return None

    observed_at = iso(opportunity["evidence"]["title"]["observed_at"], None)
    snapshot = datetime.fromisoformat(observed_at)
    if snapshot > clock or snapshot.astimezone(KST).date() != clock.astimezone(KST).date():
        return None

    def witness(expr, path, wanted):
        node = nodes[path]
        evidence = {k: node[k] for k in ("path", "op", "field", "quote", "locator")}
        if node["op"] == "predicate":
            if check_condition(expr, profile) != wanted:
                return None
            reference = _fact_reference(expr, profile, wanted, snapshot)
            if not reference:
                return None
            return evidence | {"result": wanted, "fact_reference": reference}
        op = node["op"]
        child_state = {"met": "unmet", "unmet": "met"}[wanted] if op == "not" else wanted
        need_all = op == "not" or (op == "all") == (wanted == "met")
        parts = []
        for i, child in enumerate(expr["conditions"]):
            part = witness(child, f"{path}.conditions[{i}]", child_state)
            if part is None and need_all:
                return None
            if part is not None:
                parts.append(part)
                if not need_all:
                    break
        return (evidence | {"result": wanted, "children": parts}) if parts else None

    proof = witness(rule, "required", "unmet")
    if proof:
        return {
            "schema": SCHEMA,
            "policy": POLICY,
            "opportunity_id": opportunity["id"],
            "url": cert["official_url"],
            "content_sha256": cert["document_sha256"],
            "rule_sha256": digest(json_text(rule)),
            "observed_at": observed_at,
            "evaluated_at": clock.isoformat(),
            "document_scope": "complete_plaintext_bytes",
            "publisher_closure": cert["boundary"],
            "witness": proof,
            "unassessed_document_paths": deferred,
        }
    return None
