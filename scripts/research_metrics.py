"""고정 개발 공고 10건을 정답 등록 분모와 공고별 가중치로 다시 채점한다."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "verification/copilot-040/real-eligibility"))
from measures import GOLD_SHA, INPUT_SHA, frozen, leaves, ratio, rule  # noqa: E402
from metrics_v2 import shape  # noqa: E402

sys.path.pop(0)

ABSTAIN = {"NEEDS_VERIFICATION", "CONFLICTING_EVIDENCE"}
ELIGIBILITY = ABSTAIN | {"ELIGIBLE", "INELIGIBLE"}
READINESS = ELIGIBILITY | {"CONDITIONAL"}


def aggregate(notices):
    """공고별 등록 건수를 합산하고 분모가 있는 공고별 비율을 균등 평균한다."""
    metrics = {}
    for name in sorted(set().union(*(r.keys() for r in notices))):
        counts = [r[name] for r in notices if name in r]
        defined = [Fraction(n, d) for n, d in counts if d]
        metrics[name] = {
            "micro": ratio(sum(n for n, _ in counts), sum(d for _, d in counts)),
            "macro_rate": round(float(sum(defined) / len(defined)), 4) if defined else None,
            "macro_defined_notices": len(defined),
            "registered_notices": len(counts),
        }
    return metrics


def decision_counts(expected, submitted, *, readiness=False):
    """누락 예측도 등록 분모에 넣는다. 유보는 실제로 유보를 반환했을 때만 센다."""
    labels = READINESS if readiness else ELIGIBILITY
    if (
        submitted.keys() - expected.keys()
        or set(expected.values()) - labels
        or set(submitted.values()) - (labels | {None, "MISSING"})
    ):
        raise ValueError("등록 사례 또는 상태 어휘 불일치")
    pairs = [(label, submitted.get(key)) for key, label in expected.items()]
    prefix = "readiness" if readiness else "eligibility"
    size = len(pairs)
    stats = {
        f"{prefix}_accuracy": (sum(p == g for g, p in pairs), size),
        f"{prefix}_missing": (sum(p in (None, "MISSING") for _, p in pairs), size),
        f"{prefix}_abstention": (sum(p in ABSTAIN for _, p in pairs), size),
    }
    for label in ("CONDITIONAL",) if readiness else ("ELIGIBLE", "INELIGIBLE"):
        hit = sum(p == g == label for g, p in pairs)
        actual = sum(g == label for g, _ in pairs)
        positive = sum(p == label for _, p in pairs)
        name = label.lower()
        stats[f"{name}_recall"] = hit, actual
        if readiness:
            stats[f"{name}_precision"] = hit, positive
        else:
            stats[f"false_{name}"] = positive - hit, size - actual
    return stats


def readiness_counts(expected, submitted, *, expired=False, deadline_time_unknown=False):
    """동일 공고, 판본, 기준 시각의 준비 상태만 입력받는다."""
    scored = decision_counts(expected, submitted, readiness=True)
    if expired:
        return {"expired_readiness_excluded": (len(expected), len(expected))}
    if deadline_time_unknown and "CONDITIONAL" in expected.values():
        raise ValueError("마감 당일 종료 시각이 미상인 사례의 조건부 정답을 확인하세요.")
    return scored


def evidence_counts(registered, submitted):
    """보관자가 등록한 슬롯별 허용 근거와 정확히 일치한 출력만 센다."""
    fields = {"source_revision_sha256", "locator", "quote", "evidence_level"}
    levels = {"self_declared", "document", "issuer_verified"}
    hits = 0
    for slot, alternatives in registered.items():
        if not alternatives or any(
            not isinstance(item, dict)
            or set(item) != fields
            or not all(isinstance(v, str) and v.strip() for v in item.values())
            or not re.fullmatch(r"[0-9a-fA-F]{64}", item["source_revision_sha256"])
            or item["evidence_level"] not in levels
            for item in alternatives
        ):
            raise ValueError(
                "필수 근거 슬롯의 판본 지문, 위치, 인용 또는 증빙 수준이 유효하지 않습니다."
            )
        hits += submitted.get(slot) in alternatives
    return {"evidence_completeness": (hits, len(registered))}


def bound_rule(node):
    """비교할 때 AND/OR의 항 순서만 무시하고 값과 조상, 형제 묶음은 보존한다."""
    if shape(node) is None:
        return None
    if "kind" in node:
        return json.dumps(node, ensure_ascii=False, sort_keys=True)
    children = sorted(bound_rule(child) for child in node["conditions"])
    return json.dumps({**node, "conditions": children}, sort_keys=True, ensure_ascii=False)


def document_counts(source, expected, submitted):
    required = (expected.get("required_rule") or {}).get("value")
    gold = rule(required)
    pred = rule(submitted.get("fields", {}).get("required_rule", {}).get("value"))
    wanted = Counter(leaf for leaf in leaves(gold) if leaf[1] != "unparsed")
    returned = Counter(leaf for leaf in leaves(pred) if leaf[1] != "unparsed")
    matched = (wanted & returned).total()
    # 레거시 자료는 개별 요건의 증빙 수준을 주지 않는다. 발췌 근거의 위치 일치만 관찰한다.
    fields = {k: v for k, v in expected.items() if v is not None}
    citations = 0
    for key, field in fields.items():
        observed = submitted.get("fields", {}).get(key, {})
        url = observed.get("url")
        same_source = (
            submitted.get("attachments", {}).get(url) == field["attachment"]
            if "attachment" in field
            else url == source["official_url"]
        )
        citations += bool(
            observed.get("value") is not None
            and same_source
            and field.get("quote")
            and field.get("locator")
            and observed.get("quote") == field["quote"]
            and observed.get("locator") == field["locator"]
        )
    return {
        "typed_condition_precision": (matched, returned.total()),
        "typed_condition_recall": (matched, wanted.total()),
        "logical_shape_accuracy": (
            int(bool(gold) and shape(gold) is not None and shape(gold) == shape(pred)),
            int(bool(gold)),
        ),
        "bound_rule_accuracy": (
            int(
                bool(gold) and bound_rule(gold) is not None and bound_rule(gold) == bound_rule(pred)
            ),
            int(bool(gold)),
        ),
        "legacy_field_reference_match": (citations, len(fields)),
    }


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("중복된 JSON 키가 있습니다.")
    return result


def development_report(inputs_path, gold_path, prediction_path):
    # 고정된 개발판 지문을 확인한 뒤에만 JSON을 역직렬화한다.
    data = frozen(inputs_path, INPUT_SHA)
    gold = frozen(gold_path, GOLD_SHA)
    pred = json.loads(prediction_path.read_bytes(), object_pairs_hook=unique_keys)
    if (
        gold["partition"] != "development"
        or pred["input_sha256"] != INPUT_SHA
        or pred["working_engine_changes"]
    ):
        raise ValueError("개발 입력 또는 고정 제품 불일치")
    sources = {c["id"]: c for c in data["cases"]}
    if pred["records"].keys() - sources.keys():
        raise ValueError("등록하지 않은 공고의 예측")
    rows = []
    for case in gold["cases"]:
        key = case["id"]
        submitted = pred["records"].get(key, {})
        if submitted and submitted.get("official_url") != sources[key]["official_url"]:
            raise ValueError("공고 원문 식별자 불일치")
        stats = decision_counts(case["decisions"], submitted.get("decisions", {}))
        stats.update(document_counts(sources[key], case["fields"], submitted))
        rows.append(stats)
    records_bytes = json.dumps(
        pred["records"], sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()
    return {
        "schema": "chiron.eligibility-research-development-metrics/1",
        "partition": "development",
        "notices": len(rows),
        "product": pred["engine_revision"],
        "engine_source_sha256": pred["engine_source_sha256"],
        "task_identity": pred.get("task_identity", "historical_case_key"),
        "settings_sha256": pred["run"]["settings_sha256"],
        "input_sha256": INPUT_SHA,
        "development_gold_sha256": GOLD_SHA,
        "records_sha256_sorted_compact": hashlib.sha256(records_bytes).hexdigest(),
        "metrics": aggregate(rows),
        "unmeasured": {
            "conditional_precision_and_recall": "no_registered_readiness_labels",
            "evidence_completeness": "no_registered_requirement_evidence_slots",
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("inputs", "gold", "predictions"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    print(
        json.dumps(
            development_report(args.inputs, args.gold, args.predictions),
            ensure_ascii=False,
            indent=2,
        )
    )
