"""Explain a personal eligibility decision using public evidence and minimal fact references."""

from .eligibility_context import QUESTIONS, SENSITIVE_FIELDS
from .hybrid_extraction import supplement_policy

SOURCE_ACTIONS = {
    "SOURCE_INCOMPLETE": "공식 공고의 자격 항목 전체와 적용되는 제외 조건을 확인하세요.",
    "REJECTION_PROOF_INCOMPLETE": "공고 전체의 필수 조건과 예외 범위, 비교한 사실의 기준을 확인하세요.",
    "RULE_SCOPE_UNCONFIRMED": "추가 자격과 제외 조항이 구조화된 필수 조건에 모두 반영됐는지 확인하세요.",
    "DOCUMENT_CERTIFICATE_INVALID": "현재 공고의 원문과 자격 목록의 판본, 항목별 인용을 다시 대조하세요.",
    "LIST_STRUCTURE_UNRESOLVED": "자격 목록의 번호와 들여쓰기를 원문에서 대조하고 빠진 항목이 있는지 확인하세요.",
    "SECTION_BOUNDARY_UNCONFIRMED": "자격 항목이 어디까지 이어지는지 공식 문서의 다음 표제와 각주를 확인하세요.",
    "RULE_UNPARSED": "원문의 필수 조건과 AND, OR, 제외 조건의 적용 범위를 확인하세요.",
    "ATTACHMENT_UNVERIFIED": "공식 첨부파일에서 추가 자격조건과 예외를 확인하세요.",
    "ATTACHMENT_SCOPE_UNRESOLVED": "확보한 첨부의 자격조건이 어느 사업에 적용되는지 확인하세요.",
    "TABLE_SCOPE_UNRESOLVED": "표의 행, 열, 각주가 같은 사업의 조건을 설명하는지 확인하세요.",
    "EXCEPTION_UNRESOLVED": "예외 조항이 누구에게 어느 기간 동안 적용되는지 확인하세요.",
    "EVIDENCE_CONFLICT": "상충하는 공식 근거의 정정일과 적용 대상을 확인하세요.",
    "PROGRAM_SCOPE_UNCLEAR": "공통 요건과 개별 프로그램의 요건을 공식 원문에서 구분하세요.",
    "TERM_UNSPECIFIED": "공고가 이 조건을 어느 학기 기준으로 적용하는지 확인하세요.",
    "CORRECTION_UNCONFIRMED": "공식 정정 공고에서 바뀐 조건을 확인하세요.",
    "SOURCE_STALE": "공식 원문에 더 최근 판본이나 정정이 있는지 확인하세요.",
    "REFERENCE_DATE_UNSPECIFIED": "공식 원문에서 이 요건의 기준일을 확인하세요.",
    "REGION_UNSPECIFIED": "공식 원문에서 거주 기간을 적용하는 지역을 확인하세요.",
    "GPA_SCALE_UNSPECIFIED": "공식 성적 조건의 평점 만점을 확인하세요.",
    "GPA_SCALES_DIFFER": "공고가 서로 다른 평점 만점의 환산을 허용하는지 확인하세요.",
    "FACT_COMPARISON_UNRESOLVED": "기록한 사실과 공식 조건의 표기 또는 기준을 대조하세요.",
}

PROFILE_FIELDS = {
    "year_in": "year",
    "institution": "institution_id",
    "institution_name": "institution",
    "graduation_by": "graduation_date",
    "credential": "certifications",
    "skill": "skills_or_certifications",
    "age": "age_at_date",
    "region": "residence",
    "residency_months": "residence",
    "prior_award": "prior_awards",
    "prior_award_type": "prior_awards",
}
SIMPLE_QUESTIONS = {
    "enrollment": "현재 학적은 재학, 휴학, 졸업예정 등 어느 상태인가요?",
    "education_level": "현재 어떤 학위 과정에 재학 중인가요?",
    "year_in": "현재 몇 학년인가요?",
    "institution": "현재 어느 대학에 소속돼 있나요?",
    "institution_name": "현재 어느 대학에 소속돼 있나요?",
    "campus": "소속 캠퍼스는 어디인가요?",
    "major": "현재 소속 전공은 무엇인가요?",
    "graduation_by": "확인된 졸업 예정일 또는 졸업일은 언제인가요?",
    "multichild": "공고에 적힌 다자녀 가구 기준에 해당하나요?",
    "work_available": "공고에 적힌 일정에 근로할 수 있나요?",
}
PERIOD = {"previous_term": "직전 학기", "cumulative": "누적"}


def clarification_for_condition(check, profile):
    """Resolve a single unknown from either a missing fact or an authoritative source."""
    k = check["kind"]
    if k == "unparsed":
        return "RULE_UNPARSED", None
    if k == "training":
        return "USER_FACT_MISSING", f"‘{check['value']}’ 과정을 실제로 이수했나요?"
    if k == "nomination":
        return "USER_FACT_MISSING", f"이 공고에 필요한 {check['value']} 추천을 받았나요?"
    if k in QUESTIONS:
        question = QUESTIONS[k]
        if "period" in check:
            question = question.replace("해당 기간", PERIOD[check["period"]])
        if "term" in check:
            question = f"{check['term']} 기준입니다. {question}"
        if "test" in check or "domain" in check:
            question += f" ({check.get('test') or check['domain']})"
        if k in {"activity", "reference"}:
            question += f" ({check['value']})"
        elif k == "work_period":
            question += f" ({check['value']['start']} ~ {check['value']['end']})"
        return "USER_FACT_MISSING", question
    fin = profile.get("financial_context", {})
    if k == "gpa":
        if "scale" not in check:
            return "GPA_SCALE_UNSPECIFIED", None
        if (record := fin.get("gpa", {}).get(check["period"])) and (
            not check.get("term") or check["term"] == record.get("term")
        ):
            return "GPA_SCALES_DIFFER", None
        question = f"{PERIOD[check['period']]} 평점과 만점 기준은 무엇인가요?"
    elif k == "credits":
        question = f"{PERIOD[check['period']]}에 이수한 학점은 몇 학점인가요?"
    elif k in {"aid_bracket", "prior_award", "prior_award_type"}:
        term = check.get("term")
        if not term:
            return "TERM_UNSPECIFIED", None
        if k == "aid_bracket":
            question = f"{term} 학자금 지원구간은 몇 구간인가요?"
        elif k == "prior_award":
            question = f"{term}에 ‘{check['value']}’ 장학금을 받았나요?"
        else:
            purpose = "생활비" if check["value"] == "living" else "등록금"
            question = f"{term}에 같은 {purpose} 목적의 장학금을 받았나요?"
    elif k == "age":
        if not check.get("as_of"):
            return "REFERENCE_DATE_UNSPECIFIED", None
        question = f"{check['as_of']} 기준 만 나이는 몇 세인가요?"
    elif k in {"region", "residency_months"}:
        if k == "residency_months" and not (check.get("as_of") and check.get("region")):
            return (
                "REFERENCE_DATE_UNSPECIFIED" if not check.get("as_of") else "REGION_UNSPECIFIED"
            ), None
        residence = fin.get("residence", {})
        if not residence.get("region") or (
            check.get("basis") and residence.get("basis") != check["basis"]
        ):
            basis = {"resident_registration": "주민등록상 ", "current": "실제 "}.get(
                check.get("basis"), ""
            )
            question = (
                f"공고에서 요구하는 {basis}거주 지역은 어디인가요? 상세 주소는 필요하지 않습니다."
            )
        elif k == "residency_months" and not residence.get("since"):
            question = f"{check['as_of']}을 기준으로 해당 지역 거주를 시작한 날짜는 언제인가요?"
        else:
            return "FACT_COMPARISON_UNRESOLVED", None
    elif k in {"credential", "skill"}:
        category = "자격" if k == "credential" else "역량"
        question = f"다음 {category} 요건을 충족하나요? ‘{check['value']}’"
    elif k == "major" and profile.get("major"):
        return "FACT_COMPARISON_UNRESOLVED", None
    else:
        question = SIMPLE_QUESTIONS[k]
    return "USER_FACT_MISSING", question


def _citation(fields, field):
    item = fields.get(field) or {}
    # Avoid presenting an invented excerpt or location when the source was unavailable.
    return {
        k: item[k]
        for k in ("status", "url", "quote", "locator", "observed_at", "content_sha256")
        if item.get(k)
    }


def _source_check(code, field, fields):
    citation = _citation(fields, field)
    action = SOURCE_ACTIONS.get(code, SOURCE_ACTIONS["SOURCE_INCOMPLETE"])
    if code == "SOURCE_INCOMPLETE" and citation.get("quote"):
        action = f"공식 공고에서 다음 발췌에 이어지는 필수 조건이 있는지 확인하세요. ‘{citation['quote']}’"
    return {"code": code, "field": field, "action": action, "evidence": citation}


def explain_decision(opportunity, profile, verdict, coverage):
    fields = opportunity["evidence"]
    reasons = list(coverage["reasons"])
    reason_fields = dict(coverage.get("reason_fields", {}))
    if verdict.get("rejection_review"):
        reasons.append(verdict["rejection_review"])
        reason_fields[verdict["rejection_review"]] = [verdict["rule_source_field"]]
    supporting = verdict["rule_source_field"]
    supporting = supporting if fields.get(supporting) else None
    references = []
    pending = []
    for check in verdict["checks"]:
        field = PROFILE_FIELDS.get(check["kind"], check["kind"])
        if check["kind"] in {"gpa", "credits", "percentile", "score_100"}:
            field += "." + check["period"]
        if check["status"] != "unknown":
            # A comparison outcome is enough; never return GPA, income brackets, or award lists.
            references.append(
                {"condition_path": check["path"], "field": field, "result": check["status"]}
            )
        elif check.get("may_resolve_decision"):
            code, question = clarification_for_condition(check, profile)
            if code != "USER_FACT_MISSING":
                reasons.append(code)
                reason_fields.setdefault(code, [supporting] if supporting else [])
            elif question:
                pending.append((field, question, check["path"]))
    if verdict.get("scope_review"):
        reasons.append("PROGRAM_SCOPE_UNCLEAR")
    if verdict["decision"] == "CONFLICTING_EVIDENCE":
        reasons.append("EVIDENCE_CONFLICT")
    reasons = list(dict.fromkeys(reasons))
    questions = []
    # Do not ask for sensitive profile facts while an unresolved source blocks a decision.
    if (
        verdict["decision"] == "NEEDS_VERIFICATION"
        and coverage["complete"]
        and not reasons
        and pending
    ):
        # For equivalent unknown branches, start with a less sensitive fact when possible.
        private_financial = {
            "aid_bracket",
            "prior_awards",
            "multichild",
            "residence",
            "age_at_date",
        }
        field, question, _ = min(
            pending, key=lambda item: (item[0] in SENSITIVE_FIELDS, item[0] in private_financial)
        )
        questions.append(
            {
                "field": field,
                "question": question,
                "condition_paths": [p for f, q, p in pending if (f, q) == (field, question)],
            }
        )
    if pending:
        reasons.append("USER_FACT_MISSING")
    source_checks = []
    if verdict["decision"] in {"NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"}:
        for code in reasons:
            if code == "USER_FACT_MISSING":
                continue
            cited = reason_fields.get(code, [])
            # Missing source material is actionable without attributing it to an unrelated quote.
            for field in cited or [None]:
                source_checks.append(_source_check(code, field, fields))
    supplement = supplement_policy(opportunity, completeness=coverage)
    if coverage["complete"] and questions:
        # The public extraction route never takes an applicant profile.
        supplement = supplement | {"route": "USER_INFORMATION_REQUIRED", "next_action": "ASK_USER"}
    return {
        "completeness": coverage,
        "uncertainty_reasons": reasons,
        "clarification": {"user_questions": questions, "source_checks": source_checks},
        "decision_trace": {
            "schema": "chiron.eligibility-decision/1",
            "condition_tree_ref": "rule",
            "leaf_results_ref": "checks",
            "source_field": supporting,
            "source_evidence": _citation(fields, supporting),
            "exception_field": "exception_conditions" if verdict.get("exceptions") else None,
            "exclusion_paths": [c["path"] for c in verdict["checks"] if c.get("under_negation")],
            "compared_facts": references,
            "rule_result": verdict["confirmed_requirements"],
            "final_decision": verdict["decision"],
            "supplement": supplement,
            **(
                {"node_evidence_ref": "completeness.certificate.nodes"}
                if "certificate" in coverage
                else {}
            ),
        },
    }
