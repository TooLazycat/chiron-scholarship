"""Coverage of official requirements, independently of the applicant or fit score."""

import re

from .core import EvidenceStatus, Health, digest, iso
from .document_certificate import MARKER, NODE_PREFIX, document_certificate
from .eligibility import rule_gaps
from .notice_semantics import mandatory_rule, structured_evidence
from .proposal_scope import (
    METHOD,
    REVISION_METHOD,
    WITNESS,
    verify_list_scope,
    verify_revision_scope,
)

_REQUIRED = ("eligibility", "required_conditions", "required_rule", "excluded_conditions")
_FAILED_SCAN = {
    Health.BLOCKED,
    Health.DEGRADED,
    Health.LOGIN_REQUIRED,
    Health.RATE_LIMITED,
    Health.PARSER_FAILED,
    Health.UNSUPPORTED,
    Health.UNVERIFIED,
}
_REVIEW_REASONS = {
    "requirements_review_structure": "LIST_STRUCTURE_UNRESOLVED",
    "requirements_review_contradiction": "EVIDENCE_CONFLICT",
    "requirements_review_attachment": "ATTACHMENT_UNVERIFIED",
    "requirements_review_exception": "EXCEPTION_UNRESOLVED",
    "requirements_review_correction": "CORRECTION_UNCONFIRMED",
}


def _bound_declaration(fields, proof, url, extra=()):
    title = fields.get("title", {})
    return bool(
        url
        and proof.get("url") == url
        and title.get("method") == "listing-detail-title-match"
        and re.fullmatch(r"[0-9a-f]{64}", proof.get("content_sha256") or "")
        and all(
            row.get("status") == EvidenceStatus.VERIFIED
            and row.get("url") == url
            and row.get("content_sha256") == proof["content_sha256"]
            and row.get("quote")
            and row.get("locator")
            for row in (title, fields.get("eligibility", {}), proof, *extra)
        )
    )


def attests_reviewed_rule(opportunity, rule):
    """Check coverage *after* the proposal reviewer independently corroborates source meaning."""
    fields = opportunity["evidence"]
    if MARKER in fields:
        return requirement_completeness(opportunity, reviewed_candidate=rule)["complete"]
    proof = fields.get("requirements_declaration", {})
    span_review = (
        verify_list_scope(fields, opportunity.get("official_url"), rule)
        if WITNESS in fields
        else verify_revision_scope(fields, opportunity.get("official_url"), rule)
    )
    if not (span_review and span_review["status"] == "CORROBORATED") and (
        proof.get("method") != "detail-closed-required-list"
        or proof.get("value") != "1"
        or rule_gaps(rule)
        or not _bound_declaration(
            fields, proof, opportunity.get("official_url", fields.get("title", {}).get("url"))
        )
    ):
        return False
    if rule_gaps(rule):
        return False
    blockers = {
        "excluded_conditions",
        "exception_conditions",
        "overlap_policy",
        "required_conditions",
        "detail_table_review",
    }
    return not any(
        key in blockers
        or key.startswith(
            ("attachment_", "application_scope_", "eligibility_excerpt_", "requirements_review_")
        )
        or "_alternative_" in key
        or row.get("status") == EvidenceStatus.CONFLICT
        for key, row in fields.items()
    )


def requirement_completeness(opportunity, *, reviewed_candidate=None):
    """Describe scope from the current observation; never infer it from a matched predicate."""
    fields = opportunity["evidence"]
    reason_fields, used = {}, set()
    certificate = document_certificate(opportunity, reviewed_candidate)

    source_ids = opportunity.get("source_ids", [])
    sole_source = source_ids[0] if len(source_ids) == 1 else None
    freshness = opportunity.get("freshness", {})
    scans = freshness.get("latest_source_scans", {})
    issuers = freshness.get("qualification_sources", {})

    def mark(reason, key=None):
        linked = reason_fields.setdefault(reason, set())
        if key and key in fields:
            linked.add(key)
            used.add(key)

    for key, row in fields.items():
        if not row.get("value") and row.get("status") != EvidenceStatus.CONFLICT:
            continue
        if (
            key in _REQUIRED
            or key.startswith(NODE_PREFIX)
            or key
            in {
                MARKER,
                "exception_conditions",
                "requirements_attestation",
                "requirements_declaration",
            }
        ):
            used.add(key)
            if row.get("status") == EvidenceStatus.CONFLICT:
                mark("EVIDENCE_CONFLICT", key)
            elif row.get("status") != EvidenceStatus.VERIFIED and key != MARKER:
                mark("SOURCE_INCOMPLETE", key)
            scan = scans.get(row.get("source_id") or issuers.get(key) or sole_source, {})
            if scan.get("failure_code") or scan.get("status") in _FAILED_SCAN:
                checked = iso(scan.get("checked_at"), None)
                observed = iso(row.get("observed_at") or opportunity.get("last_observed_at"), None)
                if not checked or not observed or checked >= observed:
                    mark("SOURCE_STALE", key)
            if row.get("review_reason") == "decision_document_version_unconfirmed":
                mark("SOURCE_STALE", key)
        if key == "exception_conditions":
            mark("EXCEPTION_UNRESOLVED", key)
        elif key in {"detail_table_review", "attachment_table_review"}:
            mark("TABLE_SCOPE_UNRESOLVED", key)
        elif key.startswith("application_scope_") and key.endswith(
            (
                "_eligibility",
                "_required_conditions",
                "_exception_conditions",
                "_excluded_conditions",
            )
        ):
            mark("PROGRAM_SCOPE_UNCLEAR", key)
        elif key.startswith("eligibility_excerpt_"):
            mark("SOURCE_INCOMPLETE", key)
        elif key in _REVIEW_REASONS:
            title = fields.get("title", {})
            if (
                row.get("method") == "detail-scope-review"
                and row["value"] == _REVIEW_REASONS[key]
                and row.get("url") == title.get("url")
                and row.get("content_sha256")
                and row["content_sha256"] == title.get("content_sha256")
            ):
                mark(_REVIEW_REASONS[key], key)
        elif re.fullmatch(r"attachment_\d+", key):
            capture = fields.get("attachment_capture_" + digest(row["value"])[:16], {})
            if (
                capture.get("method") == "linked-attachment-version"
                and capture.get("url") == row["value"]
                and capture.get("content_sha256")
                and capture.get("status") == EvidenceStatus.VERIFIED
                and row.get("content_sha256") == fields.get("title", {}).get("content_sha256")
                and capture.get("value") == row.get("content_sha256")
            ):
                mark("ATTACHMENT_SCOPE_UNRESOLVED", key)
            else:
                mark("ATTACHMENT_UNVERIFIED", key)

    if certificate:
        for reason in certificate["reasons"]:
            mark(reason, MARKER)
    qualification = fields.get("eligibility", {})
    rule = (
        reviewed_candidate
        if reviewed_candidate is not None
        else structured_evidence(fields.get("required_rule", {}))
    )
    if rule is not None:
        for reason in rule_gaps(rule):
            mark(reason, "required_rule")
    elif fields.get("required_rule", {}).get("value"):
        mark("RULE_UNPARSED", "required_rule")
    # Imported/legacy records can have separately labelled clauses and a rule
    # created before those clauses arrived. Verify the whole combination on read.
    additional = [
        key
        for key in ("required_conditions", "excluded_conditions")
        if fields.get(key, {}).get("value")
    ]
    covered_additional = bool(certificate and certificate["structure_valid"]) and all(
        any(
            all(
                node[k] == fields[key].get(k) for k in ("url", "content_sha256", "locator", "quote")
            )
            and (key != "excluded_conditions" or node["op"] == "not")
            for node in certificate["nodes"]
        )
        for key in additional
    )
    if additional and not covered_additional:
        combined = mandatory_rule(
            qualification.get("value") or "",
            fields.get("required_conditions", {}).get("value"),
            fields.get("excluded_conditions", {}).get("value"),
        )
        if (
            rule != combined
            or fields.get("required_rule", {}).get("status") != EvidenceStatus.VERIFIED
        ):
            reason = "RULE_SCOPE_UNCONFIRMED" if rule is not None else "RULE_UNPARSED"
            for key in additional + ["required_rule"]:
                mark(reason, key)
    proof = fields.get("requirements_attestation", {})
    url = opportunity.get("official_url", fields.get("title", {}).get("url"))
    required_row = fields.get("required_rule", {})
    clauses = [required_row]
    if fields.get("required_conditions", {}).get("value"):
        clauses.append(fields["required_conditions"])
    bound = proof.get("method") == "detail-exhaustive-statement" and _bound_declaration(
        fields, proof, url, clauses
    )
    declared = (
        certificate["complete"] if certificate else opportunity.get("requirements_complete", bound)
    )
    if not certificate and required_row.get("method") in {
        "reviewed-public-clause",
        METHOD,
        REVISION_METHOD,
    }:
        valid_review = (
            required_row.get("status") == EvidenceStatus.VERIFIED
            and all(
                required_row.get(k) == qualification.get(k)
                for k in ("url", "content_sha256", "locator", "quote")
            )
            and attests_reviewed_rule(opportunity, rule)
        )
        if not valid_review:
            mark("SOURCE_INCOMPLETE", "required_rule")
    if proof and not bound:
        mark("SOURCE_INCOMPLETE", "requirements_attestation")
    if not declared or qualification.get("status") != EvidenceStatus.VERIFIED:
        mark("SOURCE_INCOMPLETE", "eligibility" if qualification.get("value") else None)
    reasons = set(reason_fields)
    if not reasons:
        state = "COMPLETE"
    elif "EVIDENCE_CONFLICT" in reasons:
        state = "CONFLICTING_EVIDENCE"
    elif "EXCEPTION_UNRESOLVED" in reasons:
        state = "EXCEPTION_UNRESOLVED"
    elif reasons & {"PROGRAM_SCOPE_UNCLEAR", "TABLE_SCOPE_UNRESOLVED"}:
        state = "SCOPE_UNCLEAR"
    elif reasons & {"ATTACHMENT_UNVERIFIED", "ATTACHMENT_SCOPE_UNRESOLVED"}:
        state = "ATTACHMENT_PENDING"
    else:
        state = "PARTIAL" if qualification.get("value") or rule or used else "UNKNOWN"
    if certificate:
        certificate = certificate | {
            "document_complete": certificate["complete"],
            "complete": state == "COMPLETE",
            "status": "CONFLICT"
            if state == "CONFLICTING_EVIDENCE"
            else ("VERIFIED" if state == "COMPLETE" else "PARTIAL"),
            "reasons": sorted(reasons),
        }
    return {
        **({"certificate": certificate} if certificate else {}),
        "state": state,
        "complete": state == "COMPLETE",
        "reasons": sorted(reasons),
        "evidence_fields": sorted(used),
        "reason_fields": {code: sorted(keys) for code, keys in sorted(reason_fields.items())},
    }
