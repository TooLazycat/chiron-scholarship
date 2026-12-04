"""Evaluate synthetic job matching in-process. Local experimental encoders are optional."""

import argparse
import hashlib
import json
import platform
import statistics
import sys
import time
from importlib import metadata
from pathlib import Path

from chiron.applications import _allocate
from chiron.career_matching import _eligible, _individual_text, _topics, match_experiences
from chiron.semantic_retrieval import _bm25


def optional_rank(job, records, scorer):
    eligible = _eligible(records)
    ids = list(eligible)
    documents = [_individual_text(eligible[key]) for key in ids]
    rankings = {}
    for question in job["questions"]:
        terms = _topics(question["prompt"]) or _topics(job["role"])
        scores = scorer(" ".join(sorted(terms)), documents)
        rankings[question["id"]] = sorted(
            ((value, key) for key, value in zip(ids, scores, strict=True) if value > 0),
            key=lambda row: (-row[0], row[1]),
        )
    assigned = _allocate(rankings)
    return [assigned.get(k) or "unmatched" for k in rankings]


def run(encoder_dir=None, fixture_name="development.json"):
    fixture = Path(__file__).with_name(fixture_name)
    data = json.loads(fixture.read_text(encoding="utf-8"))
    experiences = [{"status": "user_confirmed", "version": 1, **exp} for exp in data["experiences"]]
    cases = []
    for job in data["jobs"]:
        cases.append(
            (
                {
                    "role": job["role"],
                    "questions": [
                        {"id": f"q{i}", "prompt": q} for i, (q, _) in enumerate(job["questions"], 1)
                    ],
                },
                [answer for _, answer in job["questions"]],
            )
        )
    backends = {}
    for method in ("word_bm25", "korean_bm25", "context_embedding", "fusion", "evidence"):

        def predict(job, name=method):
            return [
                row["experience_id"] or "unmatched"
                for row in match_experiences(job, experiences, method=name)
            ]

        backends[method] = predict
    skipped = {}
    versions = {}
    try:
        from kiwipiepy import Kiwi
    except ImportError:
        skipped["kiwi_bm25"] = "kiwipiepy not installed in this evaluation environment"
    else:
        kiwi = Kiwi(num_workers=1)

        def morphemes(text):
            return [
                t.form for t in kiwi.tokenize(text) if t.tag.startswith(("N", "SL", "VV", "VA"))
            ]

        def kiwi_scores(query, docs):
            return _bm25([morphemes(d) for d in docs], morphemes(query))

        backends["kiwi_bm25"] = lambda job: optional_rank(job, experiences, kiwi_scores)
        versions["kiwipiepy"] = metadata.version("kiwipiepy")
    if encoder_dir is None:
        skipped["dense_local"] = "no local model directory supplied"
    else:
        from minilm import MODEL, REVISION, local_scorer

        scorer = local_scorer(encoder_dir)
        backends["dense_local"] = lambda job: optional_rank(job, experiences, scorer)
        versions.update(
            {
                "dense_model": MODEL,
                "revision": REVISION,
                "onnxruntime": metadata.version("onnxruntime"),
                "tokenizers": metadata.version("tokenizers"),
            }
        )
    metrics = {}
    for method, predictor in backends.items():
        elapsed = []
        misses = []
        expected = [key for _, keys in cases for key in keys]
        for repeat in range(4):
            started = time.perf_counter()
            actual = [key for job, _ in cases for key in predictor(job)]
            elapsed.append((time.perf_counter() - started) * 1000)
            if repeat == 0:
                first = actual
                misses = [
                    {"case": i, "expected": e, "actual": a}
                    for i, (e, a) in enumerate(zip(expected, actual, strict=True), 1)
                    if e != a
                ]
            elif actual != first:
                raise RuntimeError("Repeated predictions diverged")
        metrics[method] = {
            "correct": len(expected) - len(misses),
            "total": len(expected),
            "correct_abstentions": sum(
                e == a == "unmatched" for e, a in zip(expected, first, strict=True)
            ),
            "expected_abstentions": expected.count("unmatched"),
            "misses": misses,
            "cold_batch_ms": round(elapsed[0], 2),
            "warm_batch_median_ms": round(statistics.median(elapsed[1:]), 2),
        }
    return {
        "schema": "chiron.career-matching-evaluation/1",
        "fixture": fixture.name,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "protocol": "Synthetic development only. Four passes over identical jobs, preloaded portfolio; timings are per batch, not end-user task times.",
        "platform": platform.system() + " " + platform.machine(),
        "python": sys.version.split()[0],
        "versions": versions,
        "methods": metrics,
        "not_run": skipped,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--encoder-dir", help="Optional directory with the pinned MiniLM ARM64 ONNX and tokenizer"
    )
    parser.add_argument(
        "--fixture", choices=("development.json", "transfer.json"), default="development.json"
    )
    args = parser.parse_args()
    print(json.dumps(run(args.encoder_dir, args.fixture), indent=2, ensure_ascii=False))
