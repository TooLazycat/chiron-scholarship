"""공고와 소유자 기록을 현재 시점에 다시 대조하는 로컬 지원 준비 판정."""

import re
from datetime import UTC, datetime

from .core import KST, digest, json_text
from .decision_trace import clarification_for_condition
from .eligibility import condition_conflicts
from .financial_opportunities import funding_classification
from .financial_portfolios import qualification_award_review
from .matching import deadline_state, eligibility
from .notice_semantics import condition_rule
from .qualifications import known_at, qualification_match, qualification_snapshot
from .scoped_necessity import PREFIX as NECESSITY_PREFIX

LABELS = {
    "ELIGIBLE": "지원 가능",
    "CONDITIONAL": "조건부 가능",
    "NEEDS_VERIFICATION": "추가 확인 필요",
    "INELIGIBLE": "지원 불가",
    "CONFLICTING_EVIDENCE": "근거 충돌",
}
_SCOPED = {"nomination", "reference"}
_STAGES = {
    "documents": ("document", "application", "공고에 적힌 제출 서류를 준비하세요."),
    "selection": ("procedure", "selection", "공식 전형 절차를 확인하세요."),
    "preferred_conditions": (
        "preference",
        "preference",
        "우대 사항에 해당하는 경험이나 증빙을 확인하세요.",
    ),
    "post_selection_obligations": (
        "obligation",
        "post_selection",
        "선발 후 요구되는 활동을 확인하세요.",
    ),
}
_CITATION = ("url", "quote", "locator", "content_sha256")
_FIELD_LABELS = {
    "enrollment": "학적",
    "major": "전공",
    "year_in": "학년",
    "credential": "자격증",
    "training": "직무교육 이수",
    "prior_award": "장학금 수령 이력",
    "prior_award_type": "장학금 유형별 수령 이력",
    "gpa": "평점",
    "credits": "이수 학점",
    "aid_bracket": "학자금 지원구간",
    "graduation_by": "졸업 예정일",
    "education_level": "학위 과정",
    "institution_name": "대학",
    "institution": "대학 소속",
    "language_score": "어학 성적",
}


def source_revision(opportunity):
    """관측 시각만 달라진 재수집은 같은 판본으로 취급한다."""
    fields = {
        key: {
            k: field[k]
            for k in (*_CITATION, "value", "status", "precision", "method", "review_reason")
            if k in field
        }
        for key, field in opportunity["evidence"].items()
        if not key.startswith(NECESSITY_PREFIX)
    }
    return digest(
        json_text(
            {
                "opportunity": opportunity["id"],
                "official_url": opportunity.get("official_url"),
                "requirements": opportunity.get("requirements", []),
                "source_ids": opportunity.get("source_ids", []),
                "origin": opportunity.get("freshness", {}).get("data_origin"),
                "complete": opportunity.get("requirements_complete"),
                "evidence": fields,
            }
        )
    )


def _citation(opportunity, field):
    data = opportunity["evidence"].get(field) or {}
    title = opportunity["evidence"].get("title") or {}
    source_hash = data.get("content_sha256") or ""
    if (
        data.get("status") == "VERIFIED"
        and data.get("quote")
        and data.get("locator")
        and data.get("url") == opportunity.get("official_url")
        and data.get("url")
        and re.fullmatch(r"[0-9a-f]{64}", source_hash)
        and source_hash == title.get("content_sha256")
        and title.get("status") == "VERIFIED"
        and title.get("url") == data["url"]
    ):
        return {"field": field, **{k: data[k] for k in _CITATION}}
    return {}


def _leaves(rule, path="required", mandatory=True):
    if not rule:
        return
    if "conditions" not in rule:
        yield path, rule, mandatory
        return
    for i, child in enumerate(rule["conditions"]):
        yield from _leaves(
            child, f"{path}.conditions[{i}]", mandatory and rule["operator"] == "all"
        )


def _id(stage, kind, value):
    return digest(json_text([stage, kind, value]))[:32]


def _sources(opportunity):
    """근거 인용에서 독립적으로 읽힌 리프와 원문의 논리 범위를 함께 기록한다."""
    sources = {}
    for field in ("eligibility", "required_conditions", "excluded_conditions"):
        evidence = _citation(opportunity, field)
        if not evidence:
            continue
        raw = opportunity["evidence"][field]["value"]
        quote = " ".join(evidence["quote"].split())
        unlabelled = re.sub(
            r"^(?:(?:공통\s*)?(?:지원|신청|필수|제외|제한)\s*(?:자격|요건|조건|대상)|자격\s*요건)\s*[:：]\s*",
            "",
            quote,
        )
        if " ".join(raw.split()) not in (quote, unlabelled):
            continue
        for _, node, mandatory in _leaves(condition_rule(raw)):
            sources[json_text(node)] = (
                node,
                evidence,
                mandatory and field != "excluded_conditions",
            )
    return sources


def _tracking(tracking, row_id, opportunity, revision):
    record = tracking.get(row_id) or {}
    if (
        record.get("opportunity_id", opportunity["id"]) != opportunity["id"]
        or record.get("source_revision", revision) != revision
        or record.get("requirement_id", row_id) != row_id
    ):
        return "requires_reverification"
    return record.get("state", "not_started")


def _action_state(state, *, needs_document):
    if state == "evidence_verified" or (state == "user_confirmed" and not needs_document):
        return "met"
    return "unknown"


def _stage_requirements(opportunity, revision, tracking):
    rows = []
    fields = opportunity["evidence"]
    for field, (kind, stage, action) in _STAGES.items():
        data = fields.get(field)
        if not data or not data.get("value"):
            continue
        citation = _citation(opportunity, field)
        for line in dict.fromkeys(data["value"].splitlines()):
            line = line.strip()
            if not line:
                continue
            row_id = _id(stage, kind, line)
            bound = bool(citation and line in citation["quote"])
            optional = bool(
                re.search(
                    r"선택|택일|해당자|해당\s*시|요청\s*시|희망|제출\s*(?:면제|생략|가능)|불필요|필요\s*없|또는|우대|추후|별도\s*안내|해도\s*(?:됨|됩니다)",
                    line,
                )
            )
            if stage == "application" and re.search(r"(?:선발|선정)\s*후", line):
                optional = True
            mandatory = False if stage == "preference" else None
            # A partial sentence such as "소득에 따라 추후 안내" is an instruction
            # to consult the source, not proof that every applicant owes a file.
            named_document = re.fullmatch(
                r"[가-힣A-Za-z0-9 ()·,/-]{0,80}(?:서|표|증|증빙|사본|원본|포트폴리오)"
                r"(?:\s*(?:원본|사본|각?\s*\d+\s*부|필수|제출)){0,3}[.]?",
                line,
            )
            if (
                bound
                and not optional
                and (stage == "post_selection" or (stage == "application" and named_document))
            ):
                mandatory = True
            if (
                bound
                and stage == "application"
                and re.search(r"선택\s*(?:사항|제출)|희망자만", line)
            ):
                mandatory = False
            state = _tracking(tracking, row_id, opportunity, revision)
            trackable = bound and stage == "application" and mandatory is True
            rows.append(
                {
                    "id": row_id,
                    "kind": kind,
                    "stage": stage,
                    "description": line,
                    "mandatory": mandatory,
                    "status": _action_state(state, needs_document=False)
                    if trackable
                    else "unknown",
                    "tracking_state": state if trackable else None,
                    "trackable": trackable,
                    "action": action if bound else "공식 원문의 항목과 적용 대상을 확인하세요.",
                    "required_document": line if stage == "application" and mandatory else None,
                    "evidence": citation if bound else {},
                    "can_resolve_eligibility": False,
                    "deadline": (
                        fields["document_deadline"]["value"]
                        if stage == "application" and _citation(opportunity, "document_deadline")
                        else None
                    ),
                }
            )
    return rows


def assess_readiness(opportunity, profile, tracking=None, *, clock=None, rejection_policy="off"):
    """현재 소유자와 공고에 한정된 진행 상태를 사용해 기존 M08 판정과 준비 상태를 돌려준다."""
    revision = source_revision(opportunity)
    clock = clock or datetime.now(UTC)
    tracking = {
        key: row
        for key, row in (tracking or {}).items()
        if "updated_at" not in row or known_at(row["updated_at"], clock)
    }
    sources = _sources(opportunity)
    scoped = {}
    scoped_states = {}
    for node, _, mandatory in sources.values():
        # Only the source establishes that a progress record can affect eligibility.
        if node["kind"] not in _SCOPED or not mandatory:
            continue
        key = (node["kind"], node["value"])
        state = _tracking(tracking, _id("eligibility", *key), opportunity, revision)
        scoped_states[key] = state
        scoped[key] = _action_state(state, needs_document=node["kind"] == "reference")

    private = qualification_snapshot(profile, clock) | {
        "_scoped_requirement_results": scoped,
        "qualification_as_of": clock.astimezone(KST).date().isoformat(),
    }
    assessed = eligibility(opportunity, private, rejection_policy=rejection_policy, clock=clock)
    base = assessed["decision"]
    status = base
    paths = {p: (node, mandatory) for p, node, mandatory in _leaves(assessed["rule"])}
    rows = []
    availability = deadline_state(opportunity, clock)
    pending_actions = []
    relevant_conflict = False

    for check in assessed["checks"]:
        if check["path"] not in paths:
            continue
        node, mandatory = paths[check["path"]]
        kind, value = node["kind"], node["value"]
        _, citation, direct_source = sources.get(json_text(node), (None, {}, False))
        trusted_action = (
            kind in _SCOPED and direct_source and mandatory and assessed["completeness"]["complete"]
        )
        current = check["status"]
        fact_status = None
        row_id = (
            _id("eligibility", kind, value)
            if kind in _SCOPED
            else _id("eligibility", check["path"], node)
        )
        track_state = scoped_states.get((kind, value)) if trusted_action else None
        if kind in _SCOPED:
            document = value + " 추천서" if kind == "reference" else None
            description = document or value + " 추천"
            action = (
                f"{document}를 준비하고 해당 공고의 증빙으로 확인하세요."
                if document
                else f"{value}에 이 공고의 추천을 요청하고 추천 여부를 확인하세요."
            )
            if track_state == "rejected":
                action = "추천 거절이 확정됐는지, 이 공고에서 다시 요청할 수 있는지 확인하세요."
            if not trusted_action:
                action = "공식 원문에서 추천 요건의 적용 범위를 확인하세요."
        else:
            document = None
            description = _FIELD_LABELS.get(kind, "공고의 자격 요건")
            if kind in {"training", "credential", "major", "prior_award", "unparsed"}:
                description = str(value) if kind == "unparsed" else f"{description} ({value})"
            action = ""
            if (
                current == "unknown"
                and check.get("may_resolve_decision")
                and assessed["completeness"]["complete"]
            ):
                _, question = clarification_for_condition(check, private)
                action = question or "공식 원문에서 조건의 기준과 적용 범위를 확인하세요."
            record_kind = {
                "credential": "certification",
                "training": "training",
                "language_score": "language_score",
                "prior_award": "scholarship",
            }.get(kind)
            if record_kind:
                fact_status = qualification_match(
                    private.get("qualification_records", []),
                    record_kind,
                    node["test"] if kind == "language_score" else value,
                    term=node.get("term"),
                    as_of=node.get("as_of") or private["qualification_as_of"],
                )["status"]
                if fact_status == "expired" and current == "unknown":
                    action = (
                        "기존 기록의 유효기간이 지났습니다. 해당 기준일에 유효한 기록을 확인하세요."
                    )
            if check.get("under_negation"):
                description = f"제외 대상 해당 여부 ({description})"
                current = {"met": "unmet", "unmet": "met"}.get(current, current)
            if condition_conflicts(node, private):
                current = "conflicting"
                relevant_conflict |= bool(check.get("may_resolve_decision"))
                action = "이 요건에 연결된 기록을 대조하고 현재 유효한 사실을 확인하세요."
        if current == "met":
            action = ""
        if kind not in _SCOPED and current == "unmet" and not action:
            action = "공고의 기준과 확인된 기록을 대조하세요."
        pending = current == "unknown" and bool(check.get("may_resolve_decision"))
        if pending:
            pending_actions.append((row_id, bool(trusted_action and track_state != "rejected")))
        rows.append(
            {
                "id": row_id,
                "kind": kind,
                "description": description,
                "stage": "eligibility",
                "path": check["path"],
                "mandatory": True if mandatory else None,
                "status": current,
                "condition_status": check["status"],
                "record_status": fact_status,
                "under_negation": bool(check.get("under_negation")),
                "tracking_state": track_state,
                "trackable": trusted_action,
                "action": action,
                "required_document": document,
                "deadline": None,
                "evidence": citation or assessed["decision_trace"]["source_evidence"],
                "can_resolve_eligibility": False,
            }
        )

    if relevant_conflict and base == "NEEDS_VERIFICATION":
        status = "CONFLICTING_EVIDENCE"
    elif (
        base == "NEEDS_VERIFICATION"
        and pending_actions
        and all(open_action for _, open_action in pending_actions)
        and availability not in {"expired", "closed", "deadline_time_unknown"}
    ):
        # Completing *all* outstanding actions must produce a verified M08 decision.
        assumed = dict(scoped)
        for row in rows:
            if row["trackable"] and row["status"] == "unknown":
                assumed[(row["kind"], paths[row["path"]][0]["value"])] = "met"
        if (
            eligibility(
                opportunity,
                private | {"_scoped_requirement_results": assumed},
                rejection_policy=rejection_policy,
                clock=clock,
            )["decision"]
            == "ELIGIBLE"
        ):
            status = "CONDITIONAL"
            for row in rows:
                row["can_resolve_eligibility"] = (
                    len(pending_actions) == 1 and row["id"] == pending_actions[0][0]
                )

    clarification = dict(assessed["clarification"])
    actionable_paths = {r["path"] for r in rows if r["trackable"] or r["status"] == "conflicting"}
    clarification["user_questions"] = [
        q
        for q in clarification["user_questions"]
        if not set(q["condition_paths"]).issubset(actionable_paths)
    ]
    if len(pending_actions) == 1 and not clarification["source_checks"]:
        for row in rows:
            if row["id"] == pending_actions[0][0] and row["action"] and not row["trackable"]:
                row["can_resolve_eligibility"] = True

    # Older imported records may retain a narrower legacy predicate list. A new
    # user confirmation cannot repair a disagreement between that list and the notice.
    evaluated = {json_text(node) for node, _ in paths.values()}
    for node_key, (node, evidence, mandatory) in sources.items():
        if (
            mandatory
            and node["kind"] in _SCOPED | {"training", "prior_award"}
            and node_key not in evaluated
        ):
            if status != "CONFLICTING_EVIDENCE":
                status = "NEEDS_VERIFICATION"
            clarification["source_checks"] = [
                *clarification["source_checks"],
                {
                    "code": "RULE_SCOPE_UNCONFIRMED",
                    "field": evidence["field"],
                    "action": "공식 원문에 명시된 필수 요건이 저장된 전체 조건식에 반영됐는지 확인하세요.",
                    "evidence": evidence,
                },
            ]
    if opportunity.get("freshness", {}).get("legacy_fixture_conflict"):
        status = "CONFLICTING_EVIDENCE"
        clarification["source_checks"] = [
            *clarification["source_checks"],
            {
                "code": "EVIDENCE_CONFLICT",
                "field": None,
                "action": "합성 자료와 공식 공고의 출처가 일치하는지 대조하세요.",
                "evidence": {},
            },
        ]
    if clarification["source_checks"]:
        for row in rows:
            row["can_resolve_eligibility"] = False

    for issue in clarification["source_checks"]:
        rows.append(
            {
                "id": _id("source", issue["code"], issue["field"]),
                "kind": "source_check",
                "description": issue["action"],
                "mandatory": None,
                "stage": "eligibility",
                "status": "unknown",
                "action": issue["action"],
                "trackable": False,
                "tracking_state": None,
                "required_document": None,
                "deadline": None,
                "evidence": issue["evidence"],
                "can_resolve_eligibility": False,
            }
        )
    rows.extend(_stage_requirements(opportunity, revision, tracking))
    result = {
        "status": status,
        "label": LABELS[status],
        "decision": base,
        "opportunity_id": opportunity["id"],
        "source_revision": revision,
        "data_origin": opportunity.get("freshness", {}).get("data_origin"),
        "availability": availability,
        "application_deadline": (
            opportunity["evidence"]["deadline_at"]["value"]
            if _citation(opportunity, "deadline_at")
            else None
        ),
        "requirements": rows,
        "clarification": clarification,
    }
    if "rejection_proof" in assessed:
        result["rejection_proof"] = assessed["rejection_proof"]
    if (
        any(row["kind"] == "scholarship" for row in private.get("qualification_records", []))
        and funding_classification(opportunity)["status"] != "not_applicable"
        and (funding_review := qualification_award_review(private, assessed))
    ):
        result["funding_history_review"] = funding_review
    return result
