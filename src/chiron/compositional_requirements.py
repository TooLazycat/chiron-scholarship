"""Compose explicitly headed, bounded lists; independently cite the operator and every item."""

import re
from dataclasses import dataclass, replace

from .collectors.eligibility_excerpts import CONTACT
from .core import Evidence, EvidenceStatus, digest, json_text
from .eligibility import CONTEXT_GAPS, rule_gaps, validate_rule
from .notice_semantics import application_section, condition_rule

_SUBJECT = re.compile(
    r"^(?:(?:공통\s*)?(?:지원|신청|참가|선발)\s*(?:자격|요건|대상|조건)|필수\s*(?:요건|조건)"
    r"|(?:신청|지원)할\s*수\s*있는\s*(?:사람|학생)|누가\s*(?:신청|지원)할\s*수\s*있나요\??)"
    r"(?=$|[\s:：])\s*[:：]?\s*"
)
_EXCLUDE = re.compile(r"^(?:지원\s*제외\s*(?:대상|조건)|제외\s*(?:조건|대상|요건))\s*[:：]?\s*")
_CLOSED = re.compile(
    r"(?:(?:이|위|상기)\s*(?:밖에|외에|이외에|이외의|외의)\s*)?"
    r"(?:다른|별도(?:의)?|추가(?:적인)?)\s*(?:지원\s*)?(?:자격|조건|요건)"
    r"(?:\s*제한)?(?:\s*(?:이나|이나 별도의|및|과|과 추가|도)\s*제외\s*(?:기준|조건|요건))?"
    r"(?:은|는|이|가)?\s*없(?:습니다|음|다)[.]?"
)
# A complete sentence expressly closes exceptions as well as additional requirements.
NO_EXTRA_EXCEPTIONS = re.compile(
    r"(?:추가로\s*적용되는|별도의?)\s*(?:지원|자격)?\s*(?:요건|조건)\s*(?:이나|및)\s*예외(?:는|가)\s*없(?:습니다|다)\.?"
)
_RESTATED_ANY = re.compile(
    r"위\s*(두|세|네|[2-4])\s*학적\s*중\s*하나면\s*(?:신청|지원)할\s*수\s*있으며\s*"
    r"(?:추가|별도)\s*(?:조건|요건)(?:은|이)\s*없(?:습니다|다)\.?"
)
_SECTION_END = re.compile(
    r"^(?:신청\s*(?:기간|방법|절차)|접수\s*(?:기간|방법)|제출\s*서류|문의(?:처)?"
    r"|선발\s*(?:일정|우대)|발표\s*일정|우대\s*(?:조건|사항|대상))(?=$|\s*[:：])"
)
_NUM = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8}
_QUANTITY = r"(?:(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟)\s*(?:가지|개|항목)\s*(?:의\s*)?)?"
_SCOPE = re.compile(
    r"^(?:(?:다음|아래|다음의|아래의|다음에\s*열거된|아래에\s*열거된)(?:을|를)?\s*)?"
    + _QUANTITY
    + r"(?:(?:자격\s*)?(?:조건|요건|항목|사항)(?:들)?\s*(?:을|를|에|의)?\s*)?"
    r"(?:중(?:에서)?\s*)?"
    r"(?P<op>어느\s*하나에도|하나도|어느\s*하나라도|하나\s*이상|(?:어느\s*)?하나|모두|전부|각각)"
    r"(?:을|를|에)?\s*(?P<verb>(?:충족|만족|해당)(?:하지\s*않는|하지\s*않아야|해야|하여야|하는|한|되거나|되는|할|함)?)?"
    r"(?:\s*(?:하는\s*사람|하는\s*학생|사람|학생|신청자|자|대상자|합니다|함|것))?\s*[:：.]?$"
)


def _separate_section(block, label):
    """Only discard positively identified administrative/preference fields on either side."""
    tail = block.value[label.end() :].strip(" :：")
    if block.review or block.kind in {"item", "table_row", "footnote"}:
        return False
    if not tail:
        return True
    if "기간" in label[0]:
        return bool(re.fullmatch(r"[\d. :~～–—/()년월일시분월화수목금토일오전후부터까지-]+", tail))
    if "우대" in label[0]:
        # A secondary heading sometimes also includes binding qualifications.
        # Only a whole, ordinary preference label may close the primary section.
        return bool(
            re.fullmatch(
                r"[가-힣A-Za-z0-9]{1,30}\s*(?:전공자|자격증\s*소지자)|재학생|휴학생|졸업생|다자녀\s*가구",
                tail,
            )
        )
    return False


def _operator(text):
    # A negated single predicate has an unambiguous complement. A bare
    # multi-item negation does not tell us whether none or not-all is intended.
    if re.fullmatch(
        r"(?:다음|아래)(?:의)?\s*조건에\s*해당하지\s*않는\s*(?:사람|학생|자)[:：.]?", text.strip()
    ):
        return "none", 1
    m = _SCOPE.fullmatch(text.strip(" :："))
    if not m:
        return None, None
    word = re.sub(r"\s", "", m["op"])
    negative = "않" in (m["verb"] or "")
    # A non-negative quantifier followed by a negative verb can negate the
    # subject or the clause. Only explicit 'none' has a unique group scope.
    if word in {"하나도", "어느하나에도"}:
        op = "none" if negative else None
    elif negative:
        op = None
    else:
        op = "all" if word in {"모두", "전부", "각각"} else "any"
    count = _NUM.get(m[1], int(m[1]) if m[1] and m[1].isdigit() else None)
    return op, count


def stated_group(text):
    """원문 표제에 명시된 논리 연산자와 항목 수를 반환한다."""
    return _operator(_SUBJECT.sub("", text, count=1))


@dataclass(frozen=True)
class _Node:
    rule: dict
    block: object
    children: tuple = ()


def _group(op, children, header):
    if op == "none":
        inner = children[0] if len(children) == 1 else _group("any", children, header)
        return _group("not", (inner,), header)
    return _Node(
        {"operator": op, "conditions": [c.rule for c in children]}, header, tuple(children)
    )


def _atomic(block):
    text = block.value
    rule = condition_rule(text)
    if "operator" in rule:
        # The atom parser also supports inline compound expressions, but does not
        # expose their token spans. Do not fabricate per-node citations for them.
        rule = {"kind": "unparsed", "value": text[:240]}
    return _Node(rule, block)


def _compose_items(header, items, op, count, issues):
    top = [b for b in items if b.parent is None]
    children_by_parent = {}
    for b in items:
        children_by_parent.setdefault(b.parent, []).append(b)
    visited = set()

    def visit(siblings, quantifier, expected, parent, depth):
        if not siblings or depth > 6:
            issues.add("LIST_STRUCTURE_UNRESOLVED")
            return None
        if expected is not None and len(siblings) != expected:
            issues.add("LIST_STRUCTURE_UNRESOLVED")
        if len({b.group for b in siblings}) != 1:
            issues.add("LIST_STRUCTURE_UNRESOLVED")
        indices = [b.ordinal for b in siblings]
        if any(i is not None for i in indices) and indices != list(range(1, len(siblings) + 1)):
            issues.add("LIST_STRUCTURE_UNRESOLVED")
        result = []
        for b in siblings:
            visited.add(b.id)
            nested = children_by_parent.get(b.id)
            if nested:
                operation, size = _operator(b.value)
                if not operation:
                    issues.add("LIST_STRUCTURE_UNRESOLVED")
                    return None
                item = visit(nested, operation, size, b, depth + 1)
                if item is None:
                    return None
            else:
                item = _atomic(b)
            result.append(item)
        return _group(quantifier, result, parent)

    root = visit(top, op, count, header, 0)
    if len(visited) != len(items):
        issues.add("LIST_STRUCTURE_UNRESOLVED")
    return root


def _read_list(blocks, i, header, wording, issues):
    if (
        not wording
        and i < len(blocks)
        and blocks[i].kind in {"heading", "paragraph"}
        and _operator(blocks[i].value)[0]
    ):
        header, wording = blocks[i], blocks[i].value
        i += 1
    op, count = _operator(wording)
    start = i
    while i < len(blocks) and blocks[i].kind == "item":
        i += 1
    if not op or start == i:
        return None, i, count
    return _compose_items(header, blocks[start:i], op, count, issues), i, count


def _closed(text, root):
    if _CLOSED.fullmatch(text) or NO_EXTRA_EXCEPTIONS.fullmatch(text):
        return True
    if not root:
        return False
    # Flat, closed list witnesses retain their existing host-review path.
    if any(child.children for child in root.children) and _CLOSED.fullmatch(
        re.sub(r"제외\s*사항", "제외 기준", text)
    ):
        return True
    restatement = _RESTATED_ANY.fullmatch(text)
    if not restatement or root.rule.get("operator") != "any":
        return False
    count = int(restatement[1]) if restatement[1].isdigit() else _NUM[restatement[1]]
    statuses = {
        item.rule.get("value") for item in root.children if item.rule.get("kind") == "enrollment"
    }
    return len(statuses) == len(root.children) == count


def _fields(record, doc, root, header, end, close, issues):
    fields = dict(record.evidence)
    nodes = []
    safe = not any(
        CONTACT.search(b.text) or len(b.text) > 950 or len(b.locator) > 160 for b in (header, end)
    )

    def ev(value, b, method, status=EvidenceStatus.VERIFIED):
        return Evidence(
            value,
            doc.url,
            b.locator,
            method,
            status,
            quote=b.text,
            content_sha256=doc.content_sha256,
        )

    def emit(n, path, parent):
        if len(nodes) >= 50 or len(n.block.text) > 950 or CONTACT.search(n.block.text):
            raise ValueError("Unpublishable or oversized span")
        row = {
            "path": path,
            "parent": parent,
            "op": n.rule.get("operator", "predicate"),
            "program": None,
            "span": n.block.id,
            "count": len(n.children),
        }
        if not n.children:
            row["value"] = n.rule
        nodes.append(ev(json_text(row), n.block, "document-requirement-node"))
        for index, child in enumerate(n.children):
            emit(child, f"{path}.conditions[{index}]", path)

    if not safe:
        return replace(record, requirements_complete=False)
    if root is not None:
        try:
            validate_rule(root.rule)
            if len(json_text(root.rule)) > 1000:
                raise ValueError("Tree exceeds legacy field size")
            emit(root, "required", None)
        except ValueError:
            issues.add("LIST_STRUCTURE_UNRESOLVED")
            nodes.clear()
            root = None
    if root is not None:
        issues.update(rule_gaps(root.rule))
    if not close:
        issues.add("SECTION_BOUNDARY_UNCONFIRMED")
    blocked = bool(doc.attachments) or any(
        k.startswith(("attachment_", "application_scope_", "requirements_review_"))
        or "_alternative_" in k
        or k in {"detail_table_review", "exception_conditions", "overlap_policy"}
        or v.status == EvidenceStatus.CONFLICT
        for k, v in fields.items()
    )
    if blocked:
        issues.add("SOURCE_INCOMPLETE")
    stamp = digest(json_text([[v.value, v.locator, v.quote] for v in nodes]))
    cert = {
        "version": 1,
        "notice_id": record.key,
        "node_count": len(nodes),
        "program": None,
        "close": close,
        "issues": sorted(issues),
        "nodes_sha256": stamp,
        "boundary_sha256": digest(
            json_text([header.locator, header.text, end.locator, end.text, close])
        ),
        "start": header.locator,
        "end": end.locator,
    }
    fields["requirements_coverage"] = ev(
        json_text(cert),
        end,
        "document-requirement-coverage",
        EvidenceStatus.VERIFIED if close else EvidenceStatus.PARTIAL,
    )
    for index, node in enumerate(nodes):
        fields[f"requirement_node_{index:02d}"] = node
    # A structurally broken OR might omit an eligible alternative. Never supply
    # a narrowed replacement rule as grounds to exclude an applicant.
    structural = issues - CONTEXT_GAPS - {"RULE_UNPARSED"}
    if root and not structural:
        fields["required_rule"] = ev(json_text(root.rule), root.block, "document-composed-rule")
        fields["eligibility"] = ev(header.text, header, "document-requirement-heading")
        # Legacy exclusions can include the adjacent publisher closure. Drop that
        # suffix only when both full observed blocks reconstruct the entire quote.
        for key, role in (("excluded_conditions", "not"), ("required_conditions", None)):
            row = fields.get(key)
            if row and row.status == EvidenceStatus.VERIFIED:
                for node in nodes:
                    exclusion = _EXCLUDE.match(node.quote) if role == "not" else None
                    if (
                        (role is None or f'"op":"{role}"' in node.value)
                        and (
                            node.quote == row.quote
                            or (
                                exclusion
                                and close == "publisher_statement"
                                and row.quote == f"{node.quote} {end.text}"
                                and _closed(end.value, root)
                            )
                        )
                        and node.url == row.url
                        and node.content_sha256 == row.content_sha256
                        and node.locator.startswith(row.locator + ", block ")
                    ):
                        fields[key] = replace(
                            row,
                            locator=node.locator,
                            quote=node.quote,
                            value=node.quote[exclusion.end() :].strip()
                            if exclusion and row.quote != node.quote
                            else row.value,
                        )
                        break
        # Legacy excerpts of this exact supported heading duplicate the nodes.
        for key, row in list(fields.items()):
            if (
                key.startswith("eligibility_excerpt_")
                and row.url == doc.url
                and row.content_sha256 == doc.content_sha256
                and row.quote
                and row.quote.startswith(header.text)
                and (header.locator == row.locator or header.locator.startswith(row.locator + ","))
            ):
                fields.pop(key)
    return replace(record, evidence=fields, requirements_complete=bool(root and not issues))


def compose_requirements(record, doc, *, exhaustive_count):
    """Interpret only identifiable application sections of a verified official detail."""
    blocks = doc.blocks
    if not any(b.kind == "item" for b in blocks):
        return record
    headers = [
        (i, _SUBJECT.match(b.value))
        for i, b in enumerate(blocks)
        if b.kind in {"heading", "paragraph"} and _SUBJECT.match(b.value)
    ]
    if not headers:
        return record
    i, subject = headers[0]
    header = blocks[i]
    wording = header.value[subject.end() :].strip()
    if not (
        _operator(wording)[0]
        or not wording
        or (i + 1 < len(blocks) and blocks[i + 1].kind == "item")
    ):
        return record
    issues = set()
    if doc.issues:
        issues.add("LIST_STRUCTURE_UNRESOLVED")
    if len(headers) != 1 or any(application_section(b.value) for b in blocks):
        issues.add("PROGRAM_SCOPE_UNCLEAR")
    if i and not all(
        (label := _SECTION_END.match(b.value)) and _separate_section(b, label) for b in blocks[:i]
    ):
        issues.add("SOURCE_INCOMPLETE")
    root, i, expected = _read_list(blocks, i + 1, header, wording, issues)
    if root is None:
        issues.add("LIST_STRUCTURE_UNRESOLVED")
    end = blocks[max(0, i - 1)]
    close = None
    metadata = False
    while i < len(blocks):
        b = blocks[i]
        i += 1
        if count := exhaustive_count(b.text):
            if root and count != len(root.children):
                # The rc5 review path treats e.g. two printed options as one
                # declared clause. Do not replace its evidence with a conflicting count.
                if (
                    "requirements_declaration" in record.evidence
                    and not issues
                    and i == len(blocks)
                ):
                    return record
                issues.add("LIST_STRUCTURE_UNRESOLVED")
            if close:
                issues.add("SOURCE_INCOMPLETE")
            close, end = "publisher_statement", b
        elif _closed(b.value.strip(), root):
            if close == "publisher_statement":
                issues.add("SOURCE_INCOMPLETE")
            close, end = "publisher_statement", b
        elif (label := _EXCLUDE.match(b.value)) and not metadata and not close:
            tail = b.value[label.end() :].strip()
            leaf = condition_rule(tail) if tail else None
            if root and leaf and "operator" not in leaf and leaf.get("kind") != "unparsed":
                root = _group("all", (root, _group("not", (_Node(leaf, b),), b)), b)
                end = b
            else:
                issues.add("EXCEPTION_UNRESOLVED")
        elif (label := _SECTION_END.match(b.value)) and b.kind != "item":
            if not _separate_section(b, label):
                issues.add("SOURCE_INCOMPLETE")
            metadata = True
            if not close:
                end, close = b, "bounded_section"
        elif b.kind == "table_row" or b.review:
            issues.add("TABLE_SCOPE_UNRESOLVED")
        elif b.kind == "footnote" or re.search(r"예외|다만|단[,，]", b.value):
            issues.add("EXCEPTION_UNRESOLVED")
        else:
            # A new paragraph after an administrative label still may introduce
            # further restrictions. No unknown tail is dropped from coverage.
            issues.add("SOURCE_INCOMPLETE")
    legacy = record.evidence.get("eligibility")
    # Preserve the public single-location reviewer when the whole printed list
    # occupies its original clause and the document gives no new closure proof.
    if not close and legacy and root and not record.requirements_complete:
        clause = legacy.locator + ", block "
        if header.locator.startswith(clause) and all(
            b.locator.startswith(clause) for b in blocks if b.kind == "item"
        ):
            return record
    if expected and root and not close and not issues:
        close = "bounded_section"
    return _fields(record, doc, root, header, end, close, issues)
