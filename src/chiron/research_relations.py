"""Read-only relations for an explicitly quantified publisher list and targeted exemptions."""

import re

from .compositional_requirements import _compose_items, stated_group
from .core import ChironError, EvidenceStatus, digest
from .eligibility import rule_gaps, validate_rule
from .notice_semantics import application_section
from .rejection_proof import _ADMIN_TITLE
from .research_extraction import _public_excerpt, scoped_extraction_task
from .reviewed_nodes import leaf_meaning

_HEADING = re.compile(
    r"(?:\[(?P<group>[^\[\]]{1,40})\]\s*)?(?:지원|신청)\s*자격\s*[:：]\s*(?P<scope>.+)"
)
_BOUNDARY = re.compile(r"(?:신청\s*(?:방법|기간)|접수\s*방법|제출\s*서류)\s*[:：]?")
_EXEMPTION = re.compile(
    r"※\s*(?:\[(?P<group>[^\[\]]{1,40})\]\s*)?제\s*(?P<number>[1-9][0-9]?)\s*항\s*"
    r"「(?P<target>[^「」]{1,120})」(?:은|는)\s*「(?P<predicate>[^「」]{1,120})」"
    r"(?:인|에\s*해당하는)\s*경우\s*면제한다[.]?"
)


class _Unresolved(ValueError):
    pass


def _citation(block, source_sha):
    return {
        "source_revision_sha256": source_sha,
        "locator": block.locator,
        "quote": block.text,
        "evidence_level": "document",
    }


def _whole_plaintext(capture):
    doc = capture.document
    title = capture.record.evidence["title"]
    if not (
        title.quote == title.value == doc.title == capture.record.title
        and _ADMIN_TITLE.fullmatch(doc.title)
        and 3 <= len(doc.blocks) <= 50
    ):
        return False
    lines = [doc.title]
    for line_number, block in enumerate(doc.blocks, 2):
        match = re.fullmatch(
            r"text line ([1-9]\d{0,3}), block [1-9]\d{0,3}, chars (\d{1,3}):(\d{1,4})",
            block.locator,
        )
        if (
            not match
            or int(match[1]) != line_number
            or int(match[3]) - int(match[2]) != len(block.text)
        ):
            return False
        lines.append(" " * int(match[2]) + block.text)
    for newline in ("\n", "\r\n"):
        text = newline.join(lines)
        if any(digest(raw) == doc.content_sha256 for raw in (text, text + newline)):
            return True
    return False


def _group_header(block):
    match = _HEADING.fullmatch(block.value)
    if not match or block.kind not in {"paragraph", "heading"}:
        raise _Unresolved("QUANTIFIED_HEADING_REQUIRED")
    group = match["group"]
    if (
        group is not None
        and group != "공통"
        and (
            application_section(f"[{group}]") != (group, "")
            or re.search(r"또는|혹은|(?:^|\s)(?:및|제외|공통|예외|예시|사례)(?:\s|$)", group)
        )
    ):
        raise _Unresolved("APPLICANT_GROUP_UNRESOLVED")
    op, count = stated_group(match["scope"])
    if op is None or not count:
        raise _Unresolved("EXPLICIT_OPERATOR_AND_COUNT_REQUIRED")
    return group, op, count


def _targeted_exemptions(notes, root, group):
    exemptions = {}
    for note in notes:
        match = _EXEMPTION.fullmatch(note.text)
        if not match or match["group"] != group or root.rule.get("operator") != "all":
            raise _Unresolved("EXEMPTION_SCOPE_UNRESOLVED")
        ordinal = int(match["number"])
        if not 1 <= ordinal <= len(root.children) or ordinal in exemptions:
            raise _Unresolved("EXEMPTION_TARGET_UNRESOLVED")
        target = root.children[ordinal - 1]
        if (
            target.children
            or target.block.ordinal != ordinal
            or target.block.ordered is not True
            or target.block.value != match["target"]
        ):
            raise _Unresolved("EXEMPTION_TARGET_UNRESOLVED")
        predicate = leaf_meaning(match["predicate"])
        if "operator" in predicate or rule_gaps(predicate):
            raise _Unresolved("EXEMPTION_PREDICATE_UNRESOLVED")
        exemptions[ordinal] = note, predicate
    return exemptions


def _render(root, exemptions, group, heading, boundary, sha):
    nodes, exceptions = [], []

    def emit(path, parent, operation, block):
        nodes.append(
            {
                "path": path,
                "parent": parent,
                "operator": operation,
                "applicant_group": group,
                "citations": [_citation(block, sha)],
            }
        )

    def visit(node, path, parent, exemption=None):
        if exemption is not None:
            note, predicate = exemption
            emit(path, parent, "any", note)
            exception_path = f"{path}.conditions[1]"
            ordinary = visit(node, f"{path}.conditions[0]", path)
            emit(exception_path, path, "predicate", note)
            exceptions.append(
                {
                    "target_path": path,
                    "exception_path": exception_path,
                    "scope": group,
                    "citations": [_citation(node.block, sha), _citation(note, sha)],
                }
            )
            return {"operator": "any", "conditions": [ordinary, predicate]}
        emit(path, parent, node.rule.get("operator", "predicate"), node.block)
        if not node.children:
            return node.rule
        return {
            "operator": node.rule["operator"],
            "conditions": [
                visit(
                    child,
                    f"{path}.conditions[{i}]",
                    path,
                    exemptions.get(i + 1) if parent is None else None,
                )
                for i, child in enumerate(node.children)
            ],
        }

    expression = visit(root, "required", None)
    validate_rule(expression)
    return {
        "applicant_group": group,
        "expression": expression,
        "nodes": nodes,
        "exceptions": exceptions,
        "boundaries": [_citation(heading, sha), _citation(boundary, sha)],
    }


def _read_scopes(doc):
    # Consume the entire visible body. An unassigned note, second group, table,
    # correction or trailing paragraph may change the applicability of a clause.
    blocks = doc.blocks
    if (
        not 3 <= len(blocks) <= 50
        or blocks[-1].kind not in {"paragraph", "heading"}
        or not _BOUNDARY.fullmatch(blocks[-1].value)
    ):
        raise _Unresolved("SECTION_BOUNDARY_UNCONFIRMED")
    scopes = {}
    i = 0
    while i < len(blocks) - 1:
        heading = blocks[i]
        group, op, count = _group_header(heading)
        if group in scopes:
            raise _Unresolved("APPLICANT_GROUP_UNRESOLVED")
        i += 1
        start = i
        while i < len(blocks) - 1 and blocks[i].kind == "item":
            i += 1
        issues = set()
        root = _compose_items(heading, blocks[start:i], op, count, issues)
        if root is None or issues or rule_gaps(root.rule):
            raise _Unresolved("LIST_OR_PREDICATE_UNRESOLVED")
        start = i
        while i < len(blocks) - 1 and blocks[i].kind == "footnote":
            i += 1
        exemptions = _targeted_exemptions(blocks[start:i], root, group)
        scopes[group] = _render(root, exemptions, group, heading, blocks[i], doc.content_sha256)
    return scopes


def research_relation_review(capture, *, applicant_group=None):
    """Return a local expression for one explicit applicant group, with a proof at every path."""
    receipt = {
        "schema": "chiron.scoped-relations/1",
        "status": "NEEDS_VERIFICATION",
        "applicant_group": None,
        "expression": None,
        "nodes": [],
        "exceptions": [],
        "boundaries": [],
        "blockers": [],
        "requirements_complete": False,
    }
    try:
        task = scoped_extraction_task(capture)
        doc = capture.document
        receipt["source_sha256"] = task["source_sha256"]
        receipt["source_url_sha256"] = task["source_url_sha256"]
        if not _whole_plaintext(capture):
            raise _Unresolved("FULL_PLAINTEXT_AND_TITLE_REQUIRED")
        if any(v.status == EvidenceStatus.CONFLICT for v in capture.record.evidence.values()):
            raise _Unresolved("CONFLICTING_EVIDENCE")
        if (
            doc.url != capture.record.official_url
            or doc.attachments
            or doc.issues
            or set(task["blockers"]) - {"FOOTNOTE_SCOPE_UNRESOLVED", "SECTION_SCOPE_UNRESOLVED"}
            or any(
                b.table or b.review or not _public_excerpt(b.text, b.locator) for b in doc.blocks
            )
        ):
            raise _Unresolved("DOCUMENT_SCOPE_UNRESOLVED")
        if applicant_group is not None and not isinstance(applicant_group, str):
            raise _Unresolved("APPLICANT_GROUP_UNRESOLVED")
        scopes = _read_scopes(doc)
        if applicant_group is None:
            if len(scopes) != 1:
                raise _Unresolved("APPLICANT_GROUP_REQUIRED")
            applicant_group = next(iter(scopes))
        if (
            applicant_group not in scopes
            or len(scopes) > 1
            and (None in scopes or "공통" in scopes)
        ):
            raise _Unresolved("APPLICANT_GROUP_UNRESOLVED")
        return receipt | scopes[applicant_group] | {"status": "CORROBORATED"}
    except (ChironError, _Unresolved) as error:
        receipt["blockers"] = [error.code if isinstance(error, ChironError) else str(error)]
    except ValueError:
        receipt["blockers"] = ["EXPRESSION_BUDGET_OR_VALIDATION"]
    return receipt


def _same_json(submitted, expected):
    # Descend only along the bounded source-derived tree. JSON true cannot replace 1.
    if type(submitted) is not type(expected):
        return False
    if isinstance(expected, dict):
        return submitted.keys() == expected.keys() and all(
            _same_json(submitted[k], v) for k, v in expected.items()
        )
    if isinstance(expected, list):
        return len(submitted) == len(expected) and all(
            _same_json(a, b) for a, b in zip(submitted, expected, strict=True)
        )
    return submitted == expected


def verify_relation_review(capture, submitted, *, applicant_group=None):
    """Verify the separately requested group, complete tree, source revision and citation paths."""
    expected = research_relation_review(capture, applicant_group=applicant_group)
    return expected["status"] == "CORROBORATED" and _same_json(submitted, expected)
