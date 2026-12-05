"""공통 필수 절의 적용 선언과 개별 미충족을 공식 원문 판본에 결합한다."""

import json
import re
from dataclasses import replace
from datetime import datetime

from .collectors.eligibility_excerpts import CONTACT
from .core import KST, Evidence, EvidenceStatus, Health, canonical_url, digest, iso, json_text
from .eligibility import check_condition, condition_conflicts, rule_gaps
from .rejection_proof import _fact_reference
from .reviewed_nodes import list_item_text, match_leaf
from .section_requirements import _DOCUMENT_NOTE, _clause, _independent_member

POLICY = "scoped_necessity"
PREFIX = "scoped_necessity_"
METHOD = "official-common-necessity-v1"
SCOPE = PREFIX + "scope"
_HEADING = re.compile(
    r"공통\s*(?:필수\s*)?(?:(?:지원|신청)\s*)?(?:자격|조건|요건)(?:\s*[:：]\s*(?:아래|다음)\s*(?:요건|조건)을\s*모두\s*충족)?\s*[:：]?"
)
_DECLARATION = re.compile(
    r"(?:위|이|이상의)\s*(?P<each>각\s*)?공통\s*(?:조건|요건|자격)(?:은|는)\s*"
    r"(?:모든|전체)\s*(?:신청자|지원자)(?:에게|에)\s*(?:예외\s*없이\s*)?적용되며[,，]?\s*"
    r"(?:면제|예외)(?:\s*(?:또는|및|나|와|과)\s*대체)(?:를|할)?\s*(?:수\s*없습니다|허용하지\s*않습니다)[.]?"
)
_DOCS = re.compile(r"(?:(?:신청|지원)\s*)?(?:제출|구비)\s*서류\s*[:：]?")
_FORM = re.compile(
    r"(?:재학증명서|성적증명서|추천서|신청서|동의서)(?:\s*(?:원본|사본))?\s*(?:[1-9]\s*부)?[.]?"
)
# These are administrative words, not program names. A separately identified
# issuing institution can prefix the title; unknown free prose is unbound.
_TITLE_WORDS = {
    "공고",
    "모집",
    "지원",
    "신청",
    "안내",
    "선발",
    "참가",
    "대회",
    "공모전",
    "장학금",
    "장학생",
    "교육",
    "과정",
    "사업",
    "프로그램",
    "지원사업",
    "장학사업",
    "등록금",
    "학자금",
}
_ALLOWED_REASONS = {
    "SOURCE_INCOMPLETE",
    "RULE_UNPARSED",
    "LIST_STRUCTURE_UNRESOLVED",
    "SECTION_BOUNDARY_UNCONFIRMED",
    "RULE_SCOPE_UNCONFIRMED",
    "EXCEPTION_UNRESOLVED",
    "TERM_UNSPECIFIED",
    "GPA_SCALE_UNSPECIFIED",
    "REFERENCE_DATE_UNSPECIFIED",
}


def _neutral_title(title, issuer):
    words = title.split()
    if issuer and title.startswith(issuer + " "):
        words = title[len(issuer) :].split()
    return bool(words) and all(word in _TITLE_WORDS for word in words)


def _mandatory(heading, declaration, count):
    head = _HEADING.fullmatch(heading)
    scope = _DECLARATION.fullmatch(declaration)
    return bool(head and scope and (count == 1 or "모두" in heading or scope["each"]))


def _citation(row):
    return {k: row[k] for k in ("quote", "locator")}


def _context_hash(fields, requirements):
    # Bind the current stored facts alongside the local spans. A revised or
    # withdrawn applicability field invalidates this observation on readback.
    content = {
        key: [
            row.get(k)
            for k in (
                "value",
                "status",
                "url",
                "method",
                "locator",
                "quote",
                "content_sha256",
                "review_reason",
            )
        ]
        for key, row in fields.items()
        if not key.startswith(PREFIX)
        and (row.get("value") or row.get("status") == EvidenceStatus.CONFLICT)
    }
    return digest(json_text([content, requirements]))


def capture_common_scope(record, doc, lines, *, issuer):
    """전체 공식 평문 입력을 처리한 수집 경로에서만 국소 증거를 발행한다."""
    title = record.evidence["title"]
    if (
        doc.issues
        or doc.attachments
        or title.quote != title.value
        or not _neutral_title(title.value, issuer)
        or title.status != EvidenceStatus.VERIFIED
        or title.content_sha256 != doc.content_sha256
        or not 3 <= len(doc.blocks) <= 50
        or not lines
    ):
        return record
    # The plain-text parser supplied every nonblank line after the matched title.
    # Require one uncropped visible block per original line. Nested markup, tables,
    # merged spans and selection from an HTML subtree cannot supply this witness.
    if len(lines) != len(doc.blocks) or any(
        b.table
        or b.review
        or b.parent is not None
        or b.kind == "footnote"
        or CONTACT.search(b.text)
        or len(b.text) > 400
        or b.text != line.text
        or not b.locator.startswith(line.locator + ", block ")
        for line, b in zip(lines, doc.blocks, strict=True)
    ):
        return record
    head, *tail = doc.blocks
    if not _HEADING.fullmatch(head.text):
        return record
    end = [i for i, b in enumerate(tail) if _DECLARATION.fullmatch(b.text)]
    if len(end) != 1 or not 1 <= end[0] <= 15:
        return record
    members, declaration, rest = tail[: end[0]], tail[end[0]], tail[end[0] + 1 :]
    if not _mandatory(head.text, declaration.text, len(members)):
        return record
    if rest and (
        not _DOCS.fullmatch(rest[0].text)
        or any(
            not (_FORM.fullmatch(b.value) or _DOCUMENT_NOTE.fullmatch(b.value)) for b in rest[1:]
        )
    ):
        return record
    if (
        any(b.kind != "item" or not b.group or not _independent_member(b.value) for b in members)
        or len({b.group for b in members}) != 1
        or [b.ordinal for b in members] != list(range(1, len(members) + 1))
    ):
        return record

    def field(value, b):
        return Evidence(
            value,
            doc.url,
            b.locator,
            METHOD,
            EvidenceStatus.VERIFIED,
            quote=b.text,
            content_sha256=doc.content_sha256,
        )

    parts = {
        PREFIX + "heading": field(head.value, head),
        PREFIX + "applicability": field(declaration.value, declaration),
    }
    for i, block in enumerate(members):
        parts[PREFIX + f"item_{i:02d}"] = field(json_text(_clause(block.value)), block)
    stored = record.storage()
    manifest = [
        1,
        record.key,
        issuer,
        _context_hash(stored["evidence"], stored["requirements"]),
        digest(json_text([[k, v.value, v.locator, v.quote] for k, v in sorted(parts.items())])),
    ]
    parts[SCOPE] = field(json_text(manifest), declaration)
    return replace(record, evidence=record.evidence | parts)


def scoped_proof(opportunity, profile, coverage, *, clock):
    fields = opportunity["evidence"]
    scope = fields.get(SCOPE) or {}
    if not scope or not isinstance(clock, datetime) or clock.utcoffset() is None:
        return None
    title = fields.get("title") or {}
    url, revision = opportunity.get("official_url"), title.get("content_sha256")
    freshness = opportunity.get("freshness") or {}
    ids = opportunity.get("source_ids") or []
    scans = freshness.get("latest_source_scans") or {}
    scan = scans.get(ids[0]) if len(ids) == 1 else None
    observed = iso(title.get("observed_at"), None)
    if not (
        url
        and opportunity["id"] == digest(canonical_url(url))[:32]
        and isinstance(revision, str)
        and re.fullmatch("[a-f0-9]{64}", revision)
        and title.get("method") == "listing-detail-title-match"
        and title.get("status") == EvidenceStatus.VERIFIED
        and title.get("url") == url
        and title.get("value") == title.get("quote") == opportunity.get("title")
        and observed
        and scan
        and scan.get("status") == Health.WORKING
        and not scan.get("failure_code")
        and iso(scan.get("checked_at"), None) == observed
        and not freshness.get("legacy_fixture_conflict")
        and not (opportunity.get("notice_analysis") or {}).get("tracks")
        and not set(coverage["reasons"]) - _ALLOWED_REASONS
    ):
        return None
    snapshot = datetime.fromisoformat(observed)
    if snapshot > clock or clock.astimezone(KST).date() != snapshot.astimezone(KST).date():
        return None
    rows = {k: v for k, v in fields.items() if k.startswith(PREFIX) and k != SCOPE}
    known = {PREFIX + "heading", PREFIX + "applicability"}
    keys = sorted(set(rows) - known)
    if not (
        1 <= len(keys) <= 15
        and known <= rows.keys()
        and keys == [PREFIX + f"item_{i:02d}" for i in range(len(keys))]
        and all(
            r.get("status") == EvidenceStatus.VERIFIED
            and r.get("method") == METHOD
            and r.get("url") == url
            and r.get("content_sha256") == revision
            and r.get("quote")
            and r.get("locator")
            and not r.get("review_reason")
            and iso(r.get("observed_at"), None) == observed
            for r in [*rows.values(), scope]
        )
    ):
        return None
    heading, declaration = rows[PREFIX + "heading"], rows[PREFIX + "applicability"]
    try:
        manifest = json.loads(scope.get("value") or "")
    except (ValueError, TypeError, RecursionError):
        return None
    if not (
        isinstance(manifest, list)
        and len(manifest) == 5
        and manifest[:2] == [1, opportunity["id"]]
        and isinstance(manifest[2], str)
        and _neutral_title(title["value"], manifest[2])
        and manifest[3] == _context_hash(fields, opportunity.get("requirements", []))
        and manifest[4]
        == digest(
            json_text([[k, v["value"], v["locator"], v["quote"]] for k, v in sorted(rows.items())])
        )
        and _mandatory(heading["quote"], declaration["quote"], len(keys))
        and scope["quote"] == declaration["quote"]
        and scope["locator"] == declaration["locator"]
    ):
        return None
    for key, row in fields.items():
        if (
            row.get("status") == EvidenceStatus.CONFLICT
            or row.get("value")
            and (
                key.startswith(("attachment_", "application_scope_", "eligibility_excerpt_"))
                or "_alternative_" in key
                or key in {"detail_table_review", "overlap_policy"}
                or key.startswith("requirements_review_")
                and key not in {"requirements_review_exception", "requirements_review_structure"}
            )
        ):
            return None
        if (
            key in {"requirements_review_exception", "exception_conditions"}
            and row.get("value")
            and not (
                row.get("url") == url
                and row.get("content_sha256") == revision
                and (
                    row.get("locator") == declaration["locator"]
                    or declaration["locator"].startswith((row.get("locator") or "?") + ", block ")
                )
            )
        ):
            return None
    for key in keys:
        row = rows[key]
        node = _clause(list_item_text(row["quote"]))
        if (
            node.get("kind") not in {"enrollment", "gpa", "credits", "aid_bracket"}
            or rule_gaps(node)
            or row["value"] != json_text(node)
            or not match_leaf(row["quote"], node)
            or condition_conflicts(node, profile)
            or check_condition(node, profile) != "unmet"
        ):
            continue
        ref = _fact_reference(node, profile, "unmet", snapshot)
        if ref:
            return {
                "schema": "chiron.scoped-necessity/1",
                "policy": POLICY,
                "opportunity_id": opportunity["id"],
                "logical_basis": "individually_required_for_all_applicants",
                "url": url,
                "content_sha256": revision,
                "observed_at": observed,
                "evaluated_at": clock.isoformat(),
                "heading": _citation(heading),
                "applicability": _citation(declaration),
                "witness": _citation(row)
                | {"field": key, "predicate": node, "result": "unmet", "fact_reference": ref},
                "deferred_fields": [k for k in keys if k != key],
            }
    return None
