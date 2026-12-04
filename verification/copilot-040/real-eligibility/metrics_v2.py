"""Supplementary decision, rule-shape, evidence and coverage metrics for the fixed public development replay."""

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from measures import GOLD_SHA, INPUT_SHA, frozen, leaves, ratio, rule, summarize
from reproduce import GOLD, INPUT, STUDY, TEAM, checkout

HERE = Path(__file__).resolve().parent
ARM_FILES = ("v033", "original_main", "team", "candidate", "C-model", "D-model")
NOTICE_TYPES = {
    "dev-chosun-national-work-2026-2-3rd": ("국가근로 3차", "배정표·선발기준 첨부 명시"),
    "dev-ssu-hana-recommend-2026-2": ("재단 장학생 교내 추천", "납작해진 표의 성적 예외와 국적"),
    "dev-seoultech-woogang-2026": ("재단 장학생 교내 추천", "신편입생 환산·우선순위와 복수 근거"),
    "dev-hallym-national-excellence-stem-2026": (
        "국가우수 이공계 일시지원",
        "학과 범위와 재입학 예외",
    ),
    "dev-yonsei-gyeongwon-7th-2026": (
        "외부 재단 선발",
        "기타 사항의 첨부 참조와 불완전한 제외 목록",
    ),
    "dev-hanyang-kc-future-9th-2026": ("외부 재단 선발", "세부 전공·학교 추천·중복 수혜"),
    "dev-msu-national-work-2026-2-3rd": ("국가근로 3차", "근로 선발 이력·우선순위와 점수 체계"),
    "dev-inha-hana-2026-corrected": ("외부 재단 수정 공고", "수정본·성적 예외·장학금 용도"),
    "dev-inu-insong-2026": ("외부 재단 장학 신청", "선택 가능한 성적 기준·잔여 학기"),
    "dev-cnu-geo-insong-2026": ("학과 게시 외부 재단 장학", "학과 게시 범위·성적 기준·추천"),
}
ROUTES = {
    "DOCUMENT_STRUCTURE_REQUIRED": "문서 목록·범위 재검토",
    "SEMANTIC_REVIEW_REQUIRED": "조건의 의미 확인 필요",
    "EXTERNAL_EVIDENCE_REQUIRED": "추가 원문 근거 필요",
}


def shape(node):
    if "kind" in node:
        return "LEAF"
    operator = node.get("operator")
    children = node.get("conditions")
    if operator not in ("all", "any", "not") or not isinstance(children, list) or not children:
        return None
    if operator == "not" and len(children) != 1:
        return None
    parts = [shape(x) for x in children]
    if any(x is None for x in parts):
        return None
    if operator in ("all", "any"):
        parts.sort(key=repr)
    return operator, tuple(parts)


def operators(node):
    if "kind" in node:
        return set()
    return {node["operator"]} | set().union(*(operators(x) for x in node["conditions"]))


def values_only(scoped):
    values = Counter()
    for (_, kind, value), n in scoped.items():
        values[kind, value] += n
    return values


def absent(reason):
    return {"numerator": None, "denominator": None, "rate": None, "reason": reason}


def read(payload):
    return json.loads(payload.read_bytes())


def main(work):
    native = read(HERE / "native-rules-comparison.json")
    team = checkout(work / "engines", TEAM)
    data = frozen(team / STUDY / INPUT, INPUT_SHA)
    truth = frozen(team / STUDY / GOLD, GOLD_SHA)
    gold = {c["id"]: c for c in truth["cases"]}
    if len(gold) != 10 or set(gold) != set(NOTICE_TYPES) or len(data["synthetic_profiles"]) != 7:
        raise ValueError("Unexpected evaluation units")
    targets = {k: rule(c["fields"]["required_rule"]["value"]) for k, c in gold.items()}
    serialized = sorted(
        {s for tree in targets.values() for _, k, s in leaves(tree) if k != "unparsed"}
    )
    preds = {n: read(work / (n + "-predictions.json")) for n in ARM_FILES}
    for arm, pred in preds.items():
        expected = native["arms"][arm if arm in native["arms"] else "candidate"]
        if (
            pred["input_sha256"] != INPUT_SHA
            or pred["working_engine_changes"]
            or pred["engine_revision"] != expected["commit"]
            or pred["engine_source_sha256"] != expected["source_sha256"]
        ):
            raise ValueError(f"Wrong product or data for {arm}")
    probes = {}
    for arm, info in native["arms"].items():
        root = checkout(work / "engines", info["commit"])
        probes[arm] = json.loads(
            subprocess.check_output(
                [sys.executable, "-I", HERE / "probe_scope.py", root],
                input=json.dumps(
                    {"cases": data["cases"], "typed_gold_leaves": serialized}
                ).encode(),
            )
        )
    candidate = preds["candidate"]["records"]
    d_records = preds["D-model"]["records"]
    d_submit = read(HERE / "D-raw.json")
    d_review = read(HERE / "D-validation.json")
    if set(d_review) != set(d_submit) or set(d_submit) != {
        cid for cid, rec in candidate.items() if rec["extraction_task"]["supplement_requested"]
    }:
        raise ValueError("Cannot join source-bound tasks and proposals")
    if any(
        c["fields"] != candidate[cid]["fields"] or c.get("proposal_review") == "CORROBORATED"
        for cid, c in d_records.items()
    ):
        raise ValueError("Changed D evidence requires an independent post-review scope measurement")
    accepted = sum(v.get("proposal_review") == "CORROBORATED" for v in d_records.values())
    output = {
        "protocol": "chiron.frozen-development-metrics/2",
        "input_sha256": INPUT_SHA,
        "gold_sha256": GOLD_SHA,
        "source_commit": TEAM,
        "scorer_sha256": native["hashes"]["evaluate.py"],
        "notice_count": 10,
        "profile_count": 7,
        "evaluation_as_of": "2026-12-04",
        "arms": {},
        "cases": {},
    }
    official = {
        "C-model": read(HERE / "C-scores.json")["official"],
        "D-model": read(HERE / "D-scores.json")["official"],
    }
    for arm, pred in preds.items():
        arm_score = official[arm] if arm in official else native["arms"][arm]["metrics"]
        records = pred["records"]
        diagnostics = summarize(data, truth, pred, preds["candidate"])
        scope_probe = probes.get(arm, probes["candidate"])
        aggregate = Counter()
        operator_counts = {op: Counter() for op in ("all", "any", "not")}
        for case in data["cases"]:
            cid = case["id"]
            reference = gold[cid]
            rec = records[cid]
            desired = targets[cid]
            observed = rule(rec["fields"].get("required_rule", {}).get("value"))
            expected_leaves = Counter(leaves(desired))
            returned = Counter(leaves(observed))
            same = returned & expected_leaves
            matching_values = (values_only(expected_leaves) & values_only(returned)).total()
            support = scope_probe["admissible"]
            supported = sum(
                n for (_, k, s), n in expected_leaves.items() if k != "unparsed" and support[s]
            )
            recovered = sum(n for (_, k, s), n in same.items() if k != "unparsed" and support[s])
            truth_complete = reference["fields"]["requirements_complete"]["value"]
            marked = (
                rec["fields"].get("requirements_complete", {}).get("value")
                if arm == "C-model"
                else scope_probe["complete"][cid]
            )
            if not isinstance(truth_complete, bool) or (
                marked is not None and not isinstance(marked, bool)
            ):
                raise ValueError("Unexpected completeness annotation")
            topology = shape(desired) == shape(observed)
            for op in operators(desired):
                operator_counts[op].update(total=1, exact=int(topology))
            unavailable = sum(
                n for (_, kind, _), n in expected_leaves.items() if kind == "unparsed"
            )
            aggregate.update(
                leaf_hit=same.total(),
                value_hit=matching_values,
                leaf_pred=returned.total(),
                leaf_gold=expected_leaves.total(),
                supported=supported,
                supported_hit=recovered,
                legacy_unparsed=unavailable,
                rule_present=bool(returned),
                shape=topology,
                complete_known=marked is not None,
                complete_correct=marked == truth_complete,
                gold_complete=truth_complete,
                matched_complete=marked is True and truth_complete,
                gold_incomplete=not truth_complete,
                matched_incomplete=marked is False and not truth_complete,
                typed_rejected=expected_leaves.total() - supported - unavailable,
            )
            labels = reference["decisions"]
            actual = rec["decisions"]
            bad_deny = [
                p for p, y in labels.items() if actual[p] == "INELIGIBLE" and y != "INELIGIBLE"
            ]
            aggregate.update(
                false_deny=len(bad_deny),
                gold_eligible=sum(y == "ELIGIBLE" for y in labels.values()),
                correct_eligible=sum(y == "ELIGIBLE" and actual[p] == y for p, y in labels.items()),
                denied_eligible=sum(
                    y == "ELIGIBLE" and actual[p] == "INELIGIBLE" for p, y in labels.items()
                ),
                non_ineligible=sum(y != "INELIGIBLE" for y in labels.values()),
                abstain=sum(
                    y in ("NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE") for y in actual.values()
                ),
            )
            if cid not in output["cases"]:
                task = candidate[cid]["extraction_task"]
                text = case["body"]
                output["cases"][cid] = {
                    "origin": "team_development_official_notice_text_capture",
                    "title": case["title"],
                    "notice_type": NOTICE_TYPES[cid][0],
                    "interpretation_issue_ko": NOTICE_TYPES[cid][1],
                    "official_url": case["official_url"],
                    "input_case_id": cid,
                    "source_body_sha256_utf8": hashlib.sha256(text.encode()).hexdigest(),
                    "record_maturity": "captured_plaintext_only",
                    "capture_timestamp": None,
                    "content_type": case["content_type"],
                    "included_attachment_count": len(case.get("attachments", [])),
                    "attachment_or_appendix_mentioned": bool(re.search(r"첨부|붙임|별첨", text)),
                    "title_indicates_correction": "수정" in case["title"],
                    "historical_deadline": reference["fields"]["deadline_at"]["value"],
                    "expired_on_reporting_date": diagnostics["cases"][cid][
                        "deadline_before_2026_12_04"
                    ],
                    "gold_requirements_complete": truth_complete,
                    "count_gold_leaves": expected_leaves.total(),
                    "legacy_unparsed_gold": unavailable,
                    "candidate_route": task["route"],
                    "candidate_route_ko": ROUTES[task["route"]],
                    "candidate_scope_state": task["completeness"]["state"],
                    "candidate_reasons": task["completeness"]["reasons"],
                    "proposal_review": d_records[cid].get("proposal_review"),
                    "by_arm": {},
                }
            output["cases"][cid]["by_arm"][arm] = {
                "correct_decisions_of_seven": diagnostics["cases"][cid]["predicted_correct"],
                "false_ineligible_profiles": bad_deny,
                "returned_leaves": returned.total(),
                "matching_leaves": same.total(),
                "logical_shape_exact": topology,
                "complete_prediction": marked,
            }
        ac = diagnostics["accuracy"]
        if (
            ac["numerator"] != arm_score["decision_accuracy"]["numerator"]
            or aggregate["leaf_gold"] != 67
            or arm_score["condition_omission_rate"]["numerator"] != 67 - aggregate["leaf_hit"]
        ):
            raise ValueError("Original team numerator differs")
        evid = diagnostics["source_checks"]
        requests = (
            None
            if arm == "C-model"
            else sum(
                x["extraction_task"]["supplement_requested"]
                for x in (candidate if arm == "D-model" else records).values()
            )
        )
        a = aggregate
        stats = {
            "decision_accuracy": ac,
            "confirmed_eligible_recall": ratio(a["correct_eligible"], a["gold_eligible"]),
            "false_eligible_among_gold_noneligible": diagnostics["false_eligible_all_noneligible"],
            "false_ineligible_among_gold_nonineligible": ratio(
                a["false_deny"], a["non_ineligible"]
            ),
            "false_ineligible_among_gold_eligible": ratio(a["denied_eligible"], a["gold_eligible"]),
            "abstention": ratio(a["abstain"], 70),
            "rule_return": ratio(a["rule_present"], 10),
            "leaf_precision_ignoring_operator_path": ratio(a["value_hit"], a["leaf_pred"]),
            "leaf_recall_ignoring_operator_path": ratio(a["value_hit"], a["leaf_gold"]),
            "exact_leaf_precision": ratio(a["leaf_hit"], a["leaf_pred"]),
            "exact_leaf_recall": ratio(a["leaf_hit"], 67),
            "original_omission": ratio(67 - a["leaf_hit"], 67),
            "logical_shape_exact": ratio(a["shape"], 10),
            "logical_shape_by_gold_operator": {
                op: ratio(v["exact"], v["total"]) for op, v in operator_counts.items()
            },
            "leaf_evidence_semantic_accuracy": absent(
                "개별 리프에 독립적으로 배정한 원문 위치·인용이 없다. 67개 조건은 조건식 전체의 단일 근거 필드와 연결돼 있다."
            ),
            "gold_leaf_individual_citation_availability": ratio(0, 67),
            "fields_literal_quote_in_original_body": ratio(
                evid["literal_quote"], evid["applicable_returned"]
            ),
            "fields_exact_gold_quote_and_locator": ratio(
                evid["gold_exact_quote_locator"], evid["applicable_returned"]
            ),
            "unsupported_condition_fraction": absent(
                "자유 서술 30개에 동결 엔진별 표현 가능 여부를 독립 판정한 정답이 없다. 미해석 표시는 지원 불가 판정과 다르다."
            ),
            "original_gold_unparsed_fraction": ratio(a["legacy_unparsed"], 67),
            "typed_gold_rejected_by_native_validator": ratio(
                a["typed_rejected"], 67 - a["legacy_unparsed"]
            ),
            "omission_among_validator_supported_typed_gold": ratio(
                a["supported"] - a["supported_hit"], a["supported"]
            ),
            "all_supported_conditions_omission": absent(
                "확인된 정형 조건 이외 30개의 지원 가능성을 독립 주석하지 않아 전체 지원 조건의 분모가 확정되지 않았다."
            ),
            "completeness_prediction_coverage": ratio(a["complete_known"], 10),
            "completeness_accuracy_all_notices": ratio(a["complete_correct"], 10)
            if a["complete_known"] == 10
            else absent("이 군의 프롬프트는 완전성 출력을 요구하지 않았고 공고별 예측이 없다."),
            "completeness_accuracy_among_returned": ratio(
                a["complete_correct"], a["complete_known"]
            ),
            "complete_true_recall": ratio(a["matched_complete"], a["gold_complete"])
            if a["complete_known"] == 10
            else absent("완전성 미출력"),
            "complete_false_recall": ratio(a["matched_incomplete"], a["gold_incomplete"])
            if a["complete_known"] == 10
            else absent("완전성 미출력"),
            "supplement_request_rate": ratio(requests, 10)
            if requests is not None
            else absent("일반 모델 직접 답변군으로 보완 요청 단계가 없다."),
            "supplement_acceptance_rate_per_submitted": ratio(accepted, len(d_submit))
            if arm == "D-model"
            else absent("보완 모델 제안을 제출한 군은 D뿐이다."),
        }
        if arm == "D-model":
            delta = diagnostics["pairwise_against_frozen_reference"]
            stats["supplement_decisions_improved"] = ratio(delta["improved"], 70)
            stats["supplement_decisions_regressed"] = ratio(delta["regressed"], 70)
            stats["supplement_decisions_unchanged"] = ratio(delta["unchanged_decisions"], 70)
            stats["supplement_acceptance_rate_per_requested"] = ratio(accepted, requests)
            stats["model_batches"] = 1
        output["arms"][arm] = {
            "engine_revision": pred["engine_revision"],
            "method": pred["method"],
            "records_sha256_sorted_json_compact": hashlib.sha256(
                json.dumps(
                    records, ensure_ascii=False, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest(),
            "metrics": stats,
        }
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(main(args.workdir.resolve()), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
