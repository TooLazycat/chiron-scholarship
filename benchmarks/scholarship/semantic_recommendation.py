"""Score title relevance on a dated development corpus; no independent or private data."""

import hashlib
import json
import math
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from chiron.core import Health, Record, Scan, Source  # noqa: E402
from chiron.semantic_retrieval import score_titles  # noqa: E402
from chiron.service import Chiron  # noqa: E402

SNAPSHOT = ROOT / "benchmarks/recruitment_022/notices.json"
SOURCE_SHA256 = "7b1124e5da491cdf4aec5e543b0f1366a874b72ef87570cba14e4147ab31c46e"
# Zero-based rows of the fingerprinted public file. Labels were authored for
# development from the title and posting type, without consulting personal data.
CASES = (
    ("로봇 제어", "job", [2]),
    ("기업 법무", "job", [3, 35]),
    ("간호사", "job", [43, 81, 83]),
    ("운전원", "job", [44, 47, 51]),
    ("상수도 시설 운영", "job", [109, 110, 111]),
    ("체험형 인턴", "internship", [10, 34, 37, 57, 62, 63, 67, 73, 82, 86, 90, 93, 96, 101]),
    ("장학금", "scholarship", [15]),
    ("광고 마케팅 교육", "education", [122, 127, 129]),
    ("물류 배송", "job", [116, 117, 118, 119]),
    ("방사선사", "job", [112]),
    ("지질연대측정", "education", []),
)
STAMP = "2026-11-28T12:00:00+00:00"


def summarize(ranked, expected):
    flags = [int(item in expected) for item in ranked[:5]]
    best = sum(1 / math.log2(i + 2) for i in range(min(5, len(expected))))
    first = next((i for i, hit in enumerate(flags, 1) if hit), None)
    return {
        "returned_first_five": ranked[:5],
        "mrr_at_5": 1 / first if first else 0.0,
        "recall_at_5": sum(flags) / len(expected) if expected else None,
        "ndcg_at_5": sum(hit / math.log2(i + 2) for i, hit in enumerate(flags)) / best
        if best
        else None,
    }


def study():
    if hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest() != SOURCE_SHA256:
        raise ValueError("The labeled development corpus changed")
    rows = json.loads(SNAPSHOT.read_text(encoding="utf-8"))["records"]
    # Use a synthetic board and neutral timing/qualification for every posting.
    # This isolates title/category ranking from now-expired application windows.
    home = "https://semantic.example.org/"
    source = Source(
        "semantic-study", "Development title study", "external", home, "fixture", None, True
    )
    records = [
        Record(str(i), home + str(i), r["title"], (r["category"],), home + str(i))
        for i, r in enumerate(rows)
    ]
    documents = [(r.key, r.title) for r in records]
    labels = {r.key: i for i, r in enumerate(records)}
    results = []
    with TemporaryDirectory() as directory:
        app = Chiron(Path(directory))
        app.public.apply([Scan(source, Health.PARTIAL, STAMP, tuple(records), mode="fixture")])
        token = app.memory.create_account()["token"]
        for query, category, expected in CASES:
            app.memory.put_profile(token, {"preferred_categories": [category]})
            scores = score_titles(documents, query)
            experiments = {}
            for method in ("word_bm25", "korean_bm25", "context_embedding", "fusion"):
                ranked = sorted(
                    (key for key in scores if scores[key][method] > 0),
                    key=lambda key: (-scores[key][method], key),
                )
                experiments[method] = summarize([labels[k] for k in ranked], expected)
            result = app.recommendations(
                token, 5, keyword=query, mode="semantic", clock=datetime(2026, 11, 28, tzinfo=UTC)
            )
            experiments["personal_multi_criteria"] = summarize(
                [labels[row["opportunity"]["id"]] for row in result["items"]], expected
            )
            results.append(
                {
                    "query": query,
                    "preferred_category": category,
                    "relevant_rows": expected,
                    "methods": experiments,
                }
            )
    metrics = {}
    for method in results[0]["methods"]:
        positive = [case["methods"][method] for case in results if case["relevant_rows"]]
        metrics[method] = {
            metric: round(sum(row[metric] for row in positive) / len(positive), 4)
            for metric in ("mrr_at_5", "recall_at_5", "ndcg_at_5")
        }
        metrics[method]["negative_queries_with_hits"] = sum(
            bool(case["methods"][method]["returned_first_five"])
            for case in results
            if not case["relevant_rows"]
        )
    return {
        "source_sha256": SOURCE_SHA256,
        "titles": len(rows),
        "positive_queries": len(positive),
        "negative_queries": len(results) - len(positive),
        "metrics": metrics,
        "cases": results,
    }


if __name__ == "__main__":
    print(json.dumps(study(), ensure_ascii=False, indent=2))
