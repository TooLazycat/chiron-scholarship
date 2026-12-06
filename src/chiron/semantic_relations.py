"""Read-only joins with an explicit publisher connective and a closed source envelope."""

import re
from dataclasses import replace
from time import monotonic
from unicodedata import normalize

from .collectors.attachments import _xml
from .collectors.document_structure import document_view
from .collectors.extraction import _attachment_links, _Reader
from .collectors.office_rows import DocumentLine
from .core import ChironError, EvidenceStatus, digest
from .eligibility import rule_gaps, validate_rule
from .notice_semantics import application_section
from .rejection_proof import _ADMIN_TITLE
from .research_extraction import _bound_capture, _public_excerpt, _table_segments
from .research_relations import (
    _BOUNDARY,
    _citation,
    _read_scopes,
    _Unresolved,
    research_relation_review,
)
from .reviewed_nodes import leaf_meaning

_SHARED = re.compile(
    r"공통\s*요건과\s*해당\s*(?:전형|유형)\s*요건을\s*모두\s*충족(?:해야\s*합니다)?[.]?"
)
_LINK = re.compile(
    r"\[([^\[\]]{1,40})\]\s*본문과\s*(?:붙임|첨부)(?:의)?\s*요건을\s*모두\s*충족(?:해야\s*합니다)?[.]?"
)


def _require(ok, reason="DOCUMENT_SCOPE_UNRESOLVED"):
    if not ok:
        raise _Unresolved(reason)


def _check_groups(names, *, shared=False):
    # Compare all publisher labels before selecting a row. Keep the original
    # spelling for the exact applicant match and every citation.
    seen = set()
    for name in names:
        if shared and name == "공통":
            continue
        _require(isinstance(name, str), "APPLICANT_GROUP_UNRESOLVED")
        key = "".join(normalize("NFKC", name).split())
        _require(
            application_section(f"[{name}]") == (name, "")
            and not re.search("또는|혹은|제외|공통|예외|면제|예시|사례|및|포함", key)
            and len(re.findall("전형|트랙|부문", key)) <= 1
            and not any(key in other or other in key for other in seen),
            "APPLICANT_GROUP_UNRESOLVED",
        )
        seen.add(key)


def _check(capture):
    doc, title, links, versions = _bound_capture(capture)
    _require(title["quote"] == title["value"] == doc.title and _ADMIN_TITLE.fullmatch(doc.title))
    _require(
        not any(v.status == EvidenceStatus.CONFLICT for v in capture.record.evidence.values()),
        "CONFLICTING_EVIDENCE",
    )
    _require(
        3 <= len(doc.blocks) <= 50
        and not doc.issues
        and all(
            _public_excerpt(b.text, b.locator)
            and not re.search("정정|변경|수정|연장", b.text)
            and (b.table or not b.review)
            for b in doc.blocks
        )
    )
    return doc, title, links, versions


def _plain(doc, *, attachment):
    # Reconstruct original bytes and derive the list hierarchy again. An independently
    # supplied block.value, count, group or parent is not a source witness.
    rows = []
    for i, b in enumerate(doc.blocks, 1 if attachment else 2):
        loc = re.fullmatch(r"text line (\d+), block \d+, chars (\d{1,3}):\d+", b.locator)
        _require(loc and int(loc[1]) == i, "FULL_PLAINTEXT_AND_TITLE_REQUIRED")
        raw = " " * int(loc[2]) + b.text
        rows.append(DocumentLine(f"text line {i}", raw, raw_text=raw))
    lines = [r.text for r in rows]
    if not attachment:
        lines.insert(0, doc.title)
    _require(
        lines[0] == doc.title
        and any(
            digest(nl.join(lines) + end) == doc.content_sha256
            for nl in ("\n", "\r\n")
            for end in ("", nl)
        ),
        "FULL_PLAINTEXT_AND_TITLE_REQUIRED",
    )
    _require(
        doc
        == document_view(
            rows,
            notice_id=doc.notice_id,
            url=doc.url,
            content_sha256=doc.content_sha256,
            title=doc.title,
        ),
        "DOCUMENT_STRUCTURE_MISMATCH",
    )
    return replace(doc, blocks=doc.blocks[1:]) if attachment else doc


def _html(doc, source_body):
    # The collector's selected article alone cannot exclude an omitted sibling.
    raw = source_body.encode() if isinstance(source_body, str) else source_body
    _require(
        isinstance(raw, bytes) and len(raw) <= 64000 and digest(raw) == doc.content_sha256,
        "FULL_HTML_AND_TITLE_REQUIRED",
    )
    _require(b"<!" not in raw and b"<?" not in raw and b"xmlns" not in raw)
    article = _xml(raw, monotonic() + 1)
    _require(
        article.tag in {"article", "main"}
        and len(article) == 4
        and not (article.text or "").strip()
    )
    title, heading, data, last = article
    _require(
        all(not (n.tail or "").strip() and (n.tag == "a" or not n.attrib) for n in article.iter())
    )
    _require(title.tag == "h1" and not len(title) and title.text == doc.title)
    _require(heading.tag == "p" and not len(heading) and heading.text == doc.blocks[0].text)
    _require(not len(last) and last.text == doc.blocks[-1].text)
    reader = _Reader(None, doc.title, True)
    reader.feed(raw.decode("utf-8-sig"))
    reader.finish()
    rank = max((r for r, _ in reader.lines), default=0)
    rebuilt = document_view(
        [line for r, line in reader.lines if r == rank and line.text != doc.title],
        notice_id=doc.notice_id,
        url=doc.url,
        content_sha256=doc.content_sha256,
        title=doc.title,
        attachments=_attachment_links(reader, doc.url, rank),
    )
    _require(doc == rebuilt, "DOCUMENT_STRUCTURE_MISMATCH")
    return data, last


def _atom(rule, group, citations):
    _require(not rule_gaps(rule) and "operator" not in rule, "PREDICATE_UNRESOLVED")
    return {
        "expression": rule,
        "exceptions": [],
        "boundaries": [],
        "nodes": [
            {
                "path": "required",
                "parent": None,
                "operator": "predicate",
                "applicant_group": group,
                "citations": citations,
            }
        ],
    }


def _kinds(rule):
    # A second restriction on the same fact could override or contradict the first.
    # Leave it open until an explicit reconciliation rule is available.
    if "kind" in rule:
        return {rule["kind"]}
    kinds = set()
    for child in rule["conditions"]:
        used = _kinds(child)
        _require(rule["operator"] != "all" or kinds.isdisjoint(used), "PREDICATE_OVERLAP")
        kinds.update(used)
    return kinds


def _join(left, right, group, proof):
    expression = {"operator": "all", "conditions": [left["expression"], right["expression"]]}
    validate_rule(expression)
    _kinds(expression)
    nodes = [
        {
            "path": "required",
            "parent": None,
            "operator": "all",
            "applicant_group": group,
            "citations": proof,
        }
    ]
    notes = []
    for i, part in enumerate((left, right)):

        def move(path, index=i):
            return path.replace("required", f"required.conditions[{index}]", 1)

        nodes.extend(
            n
            | {"path": move(n["path"]), "parent": move(n["parent"]) if n["parent"] else "required"}
            for n in part["nodes"]
        )
        notes.extend(
            x | {key: move(x[key]) for key in ("target_path", "exception_path")}
            for x in part["exceptions"]
        )
    return {
        "applicant_group": group,
        "expression": expression,
        "nodes": nodes,
        "exceptions": notes,
        "boundaries": left["boundaries"] + right["boundaries"],
    }


def _table(doc, group, data, end):
    _require(
        data.tag == "table"
        and not (data.text or "").strip()
        and end.tag == "p"
        and _BOUNDARY.fullmatch(end.text)
        and _SHARED.fullmatch(doc.blocks[0].text)
    )
    rows = doc.blocks[1:-1]
    _require(len(rows) == len(data) and len(rows) >= 3 and len({b.table for b in rows}) == 1)
    for tr, row in zip(data, rows, strict=True):
        _require(tr.tag == "tr" and not (tr.text or "").strip() and len(tr) == 2 and row.table)
        _require(
            all(c.tag in {"td", "th"} and not len(c) for c in tr)
            and [c.text for c in tr] == [c.text for c in row.cells]
        )
    segments = _table_segments(rows)
    _require(len(segments) == len(rows) - 1, "TABLE_SCOPE_UNRESOLVED")
    _check_groups((s["citations"]["group"]["quote"] for s in segments), shared=True)
    parts = {}
    for s in segments:
        name = s["citations"]["group"]["quote"]
        _require(s["role"] == "required")
        citations = [
            c | {"source_revision_sha256": doc.content_sha256, "evidence_level": "document"}
            for c in s["citations"].values()
        ]
        parts[name] = _atom(leaf_meaning(s["text"]), name, citations)
    _require("공통" in parts and group in parts, "APPLICANT_GROUP_UNRESOLVED")
    result = _join(
        parts["공통"], parts[group], group, [_citation(doc.blocks[0], doc.content_sha256)]
    )
    result["boundaries"] = [_citation(doc.blocks[i], doc.content_sha256) for i in (0, -1)]
    return result


def _attached(doc, title, links, group, data, link, other):
    annex, parent, linked, versions = _check(other)
    _require(
        title == parent
        and doc.notice_id == annex.notice_id
        and links == linked
        and doc.attachments == (annex.url,)
        and versions == {annex.url: annex.content_sha256}
        and link.tag == "a"
        and link.attrib == {"href": annex.url}
        and links == {annex.url: link.text}
        and re.fullmatch(r"(?:지원|신청)\s*(?:자격|요건)\.txt", link.text),
        "ATTACHMENT_VERSION_UNCONFIRMED",
    )
    _require(
        len(doc.blocks) == 3
        and data.tag == "p"
        and not len(data)
        and data.text == doc.blocks[1].text
    )
    header, item, ref = doc.blocks
    m = _LINK.fullmatch(header.text)
    _require(m and m[1] == group, "ATTACHMENT_JOIN_UNCONFIRMED")
    annex = _plain(annex, attachment=True)
    scopes = _read_scopes(annex)
    _require(set(scopes) == {group}, "APPLICANT_GROUP_UNRESOLVED")
    left = _atom(leaf_meaning(item.text), group, [_citation(item, doc.content_sha256)])
    return _join(
        left, scopes[group], group, [_citation(b, doc.content_sha256) for b in (header, ref)]
    ) | {"attachment_sha256": annex.content_sha256, "attachment_url_sha256": digest(annex.url)}


def verified_relations(detail, *, applicant_group=None, attachments=(), source_body=None):
    """Corroborate a local tree only. Never create a global required rule or write to a record."""
    old = research_relation_review(detail, applicant_group=applicant_group)
    try:
        doc, title, links, versions = _check(detail)
        _require(doc.url == title["url"] == detail.record.official_url and not versions)
        _require(
            source_body is None
            or isinstance(source_body, (str, bytes))
            and digest(source_body) == doc.content_sha256,
            "VERSION_CONFLICT",
        )
        if not attachments and not links and not any(b.table for b in doc.blocks):
            _plain(doc, attachment=False)
            if old["status"] == "CORROBORATED":
                scopes = _read_scopes(doc)
                if set(scopes) != {None}:
                    _check_groups(scopes)
                _kinds(old["expression"])
                return old
            if not _SHARED.fullmatch(doc.blocks[0].text):
                return old
        group = applicant_group
        _require(isinstance(group, str), "APPLICANT_GROUP_REQUIRED")
        _check_groups([group])
        if attachments or links:
            _require(len(attachments) == len(links) == 1, "ATTACHMENT_SCOPE_UNRESOLVED")
            result = _attached(doc, title, links, group, *_html(doc, source_body), attachments[0])
        elif any(b.table for b in doc.blocks):
            result = _table(doc, group, *_html(doc, source_body))
        else:
            scopes = _read_scopes(replace(doc, blocks=doc.blocks[1:]))
            _check_groups(scopes, shared=True)
            _require(
                None not in scopes and "공통" in scopes and group in scopes,
                "APPLICANT_GROUP_UNRESOLVED",
            )
            result = _join(
                scopes["공통"], scopes[group], group, [_citation(doc.blocks[0], doc.content_sha256)]
            )
        return old | result | {"status": "CORROBORATED", "blockers": []}
    except (ChironError, _Unresolved, ValueError) as error:
        code = (
            error.code
            if isinstance(error, ChironError)
            else str(error)
            if isinstance(error, _Unresolved)
            else "EXPRESSION_BUDGET_OR_VALIDATION"
        )
        return old | {
            "status": "NEEDS_VERIFICATION",
            "applicant_group": None,
            "expression": None,
            "nodes": [],
            "exceptions": [],
            "boundaries": [],
            "blockers": [code],
        }
