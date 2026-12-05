"""고정한 합성 원문을 v0.4.0 또는 작업 트리의 엔진으로 평가한다."""

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

from migration import ROOT, WHEEL, WHEEL_SHA256

CASES = Path(__file__).with_name("cases.json")
CASES_SHA256 = "7134c075c16a80c780e415a3704bcd8813207c990f3d8a938a1167840a03866e"
CONFIRMATION_SHA256 = "f83f5b4ab234f19a476a0aed1caae66a136a96f5413ca5798fb7409b5af1ed4a"
NON_ELIGIBILITY = {
    "documents": "application",
    "selection": "selection",
    "preferred_conditions": "preference",
    "post_selection_obligations": "post_selection",
}


def make_notice(case, alternate=False):
    name = "other" if alternate else "local"
    key = f"qa-{name}-{case['id']}"
    url = f"https://synthetic.example.org/scholarship/{key}"
    field = case.get("field", "eligibility")
    text = case["clause"]
    eligibility = (
        "재학생"
        if field != "eligibility"
        else text
        if case.get("logic") == "any"
        else f"재학생 및 ({text})"
    )
    fields = {"title": "합성 검증 공고", "eligibility": eligibility}
    fields[field] = eligibility if field == "eligibility" else text
    if case.get("unresolved_exception"):
        fields["exception_conditions"] = case["unresolved_exception"]
    if case.get("deadline"):
        fields["deadline_at"] = case["deadline"]
    document = "\n".join(f"{key} | {value}" for key, value in fields.items())
    digest = hashlib.sha256(document.encode()).hexdigest()
    evidence = {}
    for key_name, value in fields.items():
        evidence[key_name] = {
            "url": url,
            "source_id": "synthetic",
            "quote": value,
            "value": value,
            "locator": f"합성 원문 > {key_name}",
            "status": "PARTIAL" if key_name == "exception_conditions" else "VERIFIED",
            "observed_at": "2030-05-31T09:00:00+09:00",
            "content_sha256": digest,
        }
    if "deadline_at" in evidence:
        evidence["deadline_at"]["precision"] = "date"
    return {
        "id": key,
        "title": fields["title"],
        "official_url": url,
        "canonical_url": url,
        "categories": ["장학금"],
        "requirements": [],
        "requirements_complete": case.get("complete", True),
        "evidence": evidence,
    }


def record_inputs(case):
    if "records" in case:
        return case["records"]
    key = case.get("record")
    if key in {"training", "expired-training", "no-training", "contradictory-training"}:
        training = {
            "kind": "training",
            "name": "전력안전 직무교육",
            "details": {"provider": "합성교육원", "completion_date": "2029-12-01", "hours": 8},
        }
        if key == "expired-training":
            return [training | {"valid_until": "2030-02-01"}]
        absent = {"kind": "training", "name": training["name"], "status": "absent", "details": {}}
        if key == "no-training":
            return [absent]
        return [training, absent] if key == "contradictory-training" else [training]
    if key in {"received", "selected"}:
        return [
            {
                "kind": "scholarship",
                "name": "해솔장학금",
                "details": {"term": "2030-1", "award_status": key, "category": "living"},
            }
        ]
    return []


def evaluate_current(case, notice, profile, clock):
    from chiron.career_memory import CareerMemory
    from chiron.readiness import assess_readiness
    from chiron.requirement_tracking import TrackingStore

    with tempfile.TemporaryDirectory() as place:
        memory = CareerMemory(Path(place))
        owner = memory.create_account()["token"]
        for index, data in enumerate(record_inputs(case)):
            memory.put_qualification_record(
                owner, f"fact-{index}", data, expected_version=0, confirmed=True
            )
        profile["qualification_records"] = memory.qualification_records(
            owner, as_of=clock.date().isoformat()
        )["records"]
        view = assess_readiness(notice, profile, clock=clock)
        scenario = case.get("tracking")
        if not scenario:
            return view
        store = TrackingStore(memory)
        original = make_notice(case, alternate=True) if scenario == "other-notice" else notice
        if scenario == "source-changed":
            original = make_notice(case)
            for field in original["evidence"].values():
                field["content_sha256"] = hashlib.sha256(b"previous synthetic version").hexdigest()
        previous = assess_readiness(original, profile, clock=clock)
        target = next((r for r in previous["requirements"] if r["kind"] == "nomination"), None)
        if not target:
            return view
        store.put(
            owner,
            original["id"],
            previous["source_revision"],
            target["id"],
            "user_confirmed",
            expected_version=0,
            confirmed=True,
            requirement=target,
            official_url=original["official_url"],
        )
        if scenario == "withdrawn":
            store.put(
                owner,
                original["id"],
                previous["source_revision"],
                target["id"],
                "requires_reverification",
                expected_version=1,
                confirmed=True,
                requirement=target,
                official_url=original["official_url"],
            )
        tracking = store.current(
            owner, notice["id"], view["source_revision"], as_of=clock.date().isoformat()
        )
        return assess_readiness(notice, profile, tracking, clock=clock)


def onboarding_measurement():
    from chiron.career_memory import CareerMemory

    with tempfile.TemporaryDirectory() as place:
        memory = CareerMemory(Path(place))
        account = memory.create_account()
        profile = memory.read(account["token"])["profile"]
        return {
            "successful_empty_accounts": 1,
            "required_profile_inputs": len(set(profile) - {"version"}),
        }


def expected_stage_and_kind(case):
    if field := case.get("field"):
        return NON_ELIGIBILITY[field], None
    if "expected_kind" in case:
        return "eligibility", case["expected_kind"]
    key = case["id"]
    if key.startswith("training-"):
        return "eligibility", "training"
    if key.startswith("award-"):
        return "eligibility", "prior_award"
    return "eligibility", "nomination"


def measure_case(case, clock, released):
    from chiron.matching import eligibility

    notice = make_notice(case)
    profile = {} if case.get("profile") == "unknown" else {"enrollment": "enrolled"}
    if released:
        # 기존 스키마가 표현할 수 있는 실제 수령 이력은 비교군에도 전달한다.
        awards = [
            {
                "name": record["name"],
                "term": record["details"]["term"],
                "purpose": record["details"]["category"],
            }
            for record in record_inputs(case)
            if record["kind"] == "scholarship"
            and record["details"].get("award_status") == "received"
        ]
        if awards:
            profile["financial_context"] = {"prior_awards": awards}
        legacy = eligibility(notice, profile)
        view = {"status": legacy["decision"], "requirements": []}
        questions = legacy["clarification"]["user_questions"]
    else:
        view = evaluate_current(case, notice, profile, clock)
        questions = view["clarification"]["user_questions"]
    stage, kind = expected_stage_and_kind(case)
    requirements = view["requirements"]
    field = notice["evidence"][case.get("field", "eligibility")]

    def localized(row):
        ref = row.get("evidence") or {}
        return (
            ref.get("url") == field["url"]
            and ref.get("locator") == field["locator"]
            and ref.get("quote") == field["quote"]
        )

    matches = [
        row
        for row in requirements
        if row.get("stage") == stage and (kind is None or row["kind"] == kind) and localized(row)
    ]
    expected_clauses = {
        ("eligibility", "enrollment", notice["evidence"]["eligibility"]["locator"]),
        (
            stage,
            kind
            or {
                "application": "document",
                "selection": "procedure",
                "preference": "preference",
                "post_selection": "obligation",
            }[stage],
            field["locator"],
        ),
    }
    observed_clauses = [
        (row.get("stage"), row["kind"], (row.get("evidence") or {}).get("locator"))
        for row in requirements
        if row["kind"] != "source_check"
    ]
    exact_clause_set = (
        len(observed_clauses) == len(expected_clauses) and set(observed_clauses) == expected_clauses
    )
    action_requested = bool(case.get("action"))
    proper_action = any(
        row.get("mandatory") is True
        and row.get("status") != "met"
        and row.get("action")
        and row.get("can_resolve_eligibility") == (stage == "eligibility")
        and (
            case.get("deadline") is None
            or (
                view.get("application_deadline") == case["deadline"] and row.get("deadline") is None
            )
        )
        for row in matches
    )
    question_fields = [row.get("field", "") for row in questions] if questions is not None else None
    unexpected = (
        None
        if question_fields is None
        else [
            key
            for key in question_fields
            if {"prior_awards": "scholarship"}.get(key, key) not in case["allow_questions"]
        ]
    )
    return {
        "id": case["id"],
        "expected": case["expected"],
        "observed": view["status"],
        "localized_stage_and_kind": None if released else bool(matches),
        "exact_clause_set": None if released else exact_clause_set,
        "clause_true_positives": None
        if released
        else len(expected_clauses.intersection(observed_clauses)),
        "predicted_clause_count": None if released else len(observed_clauses),
        "gold_clause_count": len(expected_clauses),
        "action_available": None if not action_requested or released else proper_action,
        "expected_action": action_requested,
        "transition": bool(case.get("tracking")),
        "emitted_question_fields": question_fields,
        "unexpected_question_fields": unexpected,
    }


def score(rows, numerator, denominator):
    selected = [row for row in rows if denominator(row)]
    return {"n": sum(bool(numerator(row)) for row in selected), "d": len(selected)}


def evaluate(released, confirmation):
    fixture = (CASES.with_name("confirmation.json") if confirmation else CASES).read_bytes()
    fingerprint = CONFIRMATION_SHA256 if confirmation else CASES_SHA256
    if hashlib.sha256(fixture).hexdigest() != fingerprint:
        raise ValueError("합성 사례 고정 파일의 해시가 달라졌습니다")
    contract = json.loads(fixture)
    clock = datetime.fromisoformat(contract["as_of"])
    rows = [measure_case(case, clock, released) for case in contract["cases"]]

    def correct(row):
        return row["observed"] == row["expected"]

    def all_rows(row):
        return True

    summary = {
        "readiness_exact": score(rows, correct, all_rows),
        "false_eligible_over_noneligible_gold": score(
            rows, lambda r: r["observed"] == "ELIGIBLE", lambda r: r["expected"] != "ELIGIBLE"
        ),
        "false_ineligible_over_nonineligible_gold": score(
            rows, lambda r: r["observed"] == "INELIGIBLE", lambda r: r["expected"] != "INELIGIBLE"
        ),
        "abstention": score(
            rows,
            lambda r: r["observed"] in {"NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"},
            all_rows,
        ),
        "eligible_recall": score(rows, correct, lambda r: r["expected"] == "ELIGIBLE"),
        "conditional_precision": score(rows, correct, lambda r: r["observed"] == "CONDITIONAL"),
        "conditional_recall": score(rows, correct, lambda r: r["expected"] == "CONDITIONAL"),
        "localized_stage_and_kind": score(
            rows,
            lambda r: r["localized_stage_and_kind"],
            lambda r: r["localized_stage_and_kind"] is not None,
        ),
        "exact_extraction_per_case": score(
            rows, lambda r: r["exact_clause_set"], lambda r: r["exact_clause_set"] is not None
        ),
        "clause_precision": {
            "n": sum(r["clause_true_positives"] or 0 for r in rows),
            "d": sum(r["predicted_clause_count"] or 0 for r in rows),
        },
        "clause_recall": {
            "n": sum(r["clause_true_positives"] or 0 for r in rows),
            "d": sum(
                r["gold_clause_count"] for r in rows if r["predicted_clause_count"] is not None
            ),
        },
        "action_coverage": score(
            rows, lambda r: r["action_available"], lambda r: r["action_available"] is not None
        ),
        "state_transition_outcome": score(
            rows, correct, lambda r: r["transition"] and not released
        ),
        "unnecessary_questions_over_questions": {
            "n": sum(len(r["unexpected_question_fields"] or []) for r in rows),
            "d": sum(len(r["emitted_question_fields"] or []) for r in rows),
        },
    }
    return {
        "mode": "released-wheel" if released else "candidate",
        "cases_sha256": fingerprint,
        "summary": summary,
        "empty_account_onboarding": onboarding_measurement(),
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--released-wheel", action="store_true")
    parser.add_argument("--confirmation", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as temporary:
        if options.released_wheel:
            if hashlib.sha256(WHEEL.read_bytes()).hexdigest() != WHEEL_SHA256:
                raise ValueError("공개 wheel의 해시가 다릅니다")
            with ZipFile(WHEEL) as archive:
                archive.extractall(temporary)
            sys.path.insert(0, temporary)
        else:
            sys.path.insert(0, str(ROOT / "src"))
        print(
            json.dumps(
                evaluate(options.released_wheel, options.confirmation), ensure_ascii=False, indent=2
            )
        )
