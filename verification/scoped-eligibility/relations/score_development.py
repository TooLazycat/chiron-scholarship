"""사전 고정한 공개 개발 입력만 추출한 뒤 개발 정답의 논리 구조와 대조한다."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]

from research_metrics import (  # noqa: E402
    GOLD_SHA,
    INPUT_SHA,
    aggregate,
    bound_rule,
    frozen,
    leaves,
    ratio,
    rule,
    shape,
)

from chiron.collectors.extraction import extract_detail  # noqa: E402
from chiron.core import Record, Source, digest, json_text  # noqa: E402
from chiron.rejection_proof import _ADMIN_TITLE  # noqa: E402
from chiron.research_relations import research_relation_review, verify_relation_review  # noqa: E402

ARMS = ("existing_field", "research_relations")


def predictions(data):
    results = {}
    for case in data["cases"]:
        url = case["official_url"]
        record = Record(case["id"], url, case["title"], ("scholarship",), url)
        origin = Source(
            f"eval:{digest(url)[:12]}",
            "공식 평가 출처",
            "external",
            f"https://{urlsplit(url).hostname}/",
            "scholarship-evaluation",
            official=True,
        )
        # The registered input is the body, not a live page or an inferred attachment.
        if case.get("attachments"):
            raise ValueError("등록한 본문 전용 입력이 다릅니다.")
        capture = extract_detail(
            record, case["body"], source=origin, content_type=case["content_type"]
        )
        review = research_relation_review(capture)
        if review["status"] == "CORROBORATED" and not verify_relation_review(capture, review):
            raise ValueError("연구 구조의 경로 또는 출처 검증 실패")
        stored = capture.record.storage()["evidence"]
        results[case["id"]] = {
            "source_sha256": digest(case["body"]),
            "official_url": url,
            "title_matches_administrative_form": bool(_ADMIN_TITLE.fullmatch(case["title"])),
            "existing_field": rule(stored.get("required_rule", {}).get("value")),
            "research_relations": rule(review["expression"]),
            "research_status": review["status"],
            "blockers": review["blockers"],
        }
    return results


def operator_counts(node):
    counts = Counter()
    if "operator" in node:
        counts[node["operator"]] += 1
        for child in node["conditions"]:
            counts.update(operator_counts(child))
    return counts


def score(tree, observed, op_counts):
    def typed(node):
        return Counter(leaf for leaf in leaves(node) if leaf[1] != "unparsed")

    wanted, actual = typed(tree), typed(observed)
    matched = (wanted & actual).total()
    exact = int(bool(observed) and bound_rule(observed) == bound_rule(tree))
    same_shape = int(bool(observed) and shape(observed) == shape(tree))
    counts = {
        "typed_condition_precision": (matched, actual.total()),
        "typed_condition_recall": (matched, wanted.total()),
        "complete_bound_tree": (exact, 1),
        "complete_tree_shape": (same_shape, 1),
        "returned_expression": (int(bool(observed)), 1),
    }
    for op in ("all", "any", "not"):
        registered = int(bool(op_counts[op]))
        counts[f"complete_bound_tree_containing_{op}"] = (exact * registered, registered)
    return counts


def run(directory):
    data = frozen(directory / "development.real.inputs.json", INPUT_SHA)
    if len(data["cases"]) != 10:
        raise ValueError("등록된 개발 표본이 아닙니다.")
    observed = predictions(data)
    prediction_sha = digest(json_text(observed))
    gold = frozen(directory / "development.real.gold.json", GOLD_SHA)
    if (
        gold["partition"] != "development"
        or len(observed) != len(gold["cases"])
        or observed.keys() != {row["id"] for row in gold["cases"]}
    ):
        raise ValueError("개발 정답과 예측의 공고 식별자가 다릅니다.")
    rows, nodes = {arm: [] for arm in ARMS}, Counter()
    annotations = 0
    for case in gold["cases"]:
        pred = observed[case["id"]]
        if pred["official_url"] != case["official_url"]:
            raise ValueError("원문 식별자가 다릅니다.")
        tree = rule(case["fields"]["required_rule"]["value"])
        if not tree or shape(tree) is None:
            raise ValueError("공개 정답의 필수 조건식이 없습니다.")
        ops = operator_counts(tree)
        nodes.update(ops)
        annotations += int("exception_bindings" in case or "exception_bindings" in case["fields"])
        for arm in ARMS:
            rows[arm].append(score(tree, pred[arm], ops))
    engine_sha = hashlib.sha256(
        b"".join(
            path.relative_to(ROOT).as_posix().encode()
            + b"\0"
            + hashlib.sha256(path.read_bytes()).digest()
            for path in sorted((ROOT / "src/chiron").rglob("*.py"))
        )
    ).hexdigest()
    return {
        "schema": "chiron.development.relation-comparison/1",
        "partition": "development",
        "development_input_sha256": INPUT_SHA,
        "development_gold_sha256": GOLD_SHA,
        "last_product_source_commit": subprocess.check_output(
            ["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--", "src/chiron"], text=True
        ).strip(),
        "working_product_source_changes": bool(
            subprocess.check_output(
                ["git", "-C", str(ROOT), "status", "--porcelain", "--", "src/chiron"]
            )
        ),
        "engine_source_sha256": engine_sha,
        "scoring_support_sha256": {
            name: digest((ROOT / name).read_bytes())
            for name in (
                "scripts/research_metrics.py",
                "verification/copilot-040/real-eligibility/metrics_v2.py",
                "verification/copilot-040/real-eligibility/measures.py",
            )
        },
        "administrative_title_matches": sum(
            p["title_matches_administrative_form"] for p in observed.values()
        ),
        "scorer_sha256": digest(Path(__file__).read_bytes()),
        "prediction_sha256_before_scoring": prediction_sha,
        "model_calls": 0,
        "registered_notices": len(observed),
        "gold_operator_occurrences": dict(sorted(nodes.items())),
        "exception_binding_annotated_notices": ratio(annotations, len(observed)),
        "exception_binding_accuracy": None,
        "arms": {arm: aggregate(rows[arm]) for arm in ARMS},
        "research_status_counts": dict(Counter(p["research_status"] for p in observed.values())),
        "research_blocker_counts": dict(
            Counter(b for p in observed.values() for b in p["blockers"])
        ),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("development_directory", type=Path)
    print(json.dumps(run(parser.parse_args().development_directory), indent=2, ensure_ascii=False))
