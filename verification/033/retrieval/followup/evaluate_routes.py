"""Compare title evidence and two off-line BGE reranking strategies on frozen panels."""

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import re
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
BASE = "4a309ec02f716b93a61a86dbe97a0361c30fe9fb"
METHODS = ("baseline", "cached", "guard", "full", "shortlist")
sys.path.insert(0, str(HERE.parent))
from compare import (  # noqa: E402
    TOKENIZER_SHA256,
    WEIGHTS_SHA256,
    Dense,
    all_panels,
    digest_json,
    ordered,
    rrf,
    summary,
)


def run(opts):
    sys.path.insert(0, str(opts.source))
    from chiron.semantic_retrieval import BOILERPLATE, korean_terms, score_titles, words

    model = None
    all_data = all_panels()
    for name, filename in (
        ("synthetic_transfer", "panel.json"),
        ("ambiguity_challenge", "counterexample.json"),
    ):
        frozen = json.loads((HERE / filename).read_bytes())
        all_data[name] = {
            "rows": [(k, title, "") for k, title in frozen["notices"].items()],
            "queries": [(q, "", expected) for q, expected in frozen["cases"]],
        }

    def measure(panel):
        pairs = [(k, title) for k, title, _ in panel["rows"]]
        titles = [title for _, title in pairs]
        position = {k: i for i, (k, _) in enumerate(pairs)}
        compact = ["".join(words(title)) for title in titles]
        vectors = {}

        def rank(query):
            nonlocal model
            scores = score_titles(pairs, query)
            sparse = ordered({k: score["fusion"] for k, score in scores.items()})
            topic = [token for token in words(query) if token not in BOILERPLATE]
            if opts.method == "guard" and len(topic) == 1 and re.fullmatch("[가-힣]+", topic[0]):
                grams = set(korean_terms(topic[0]))
                if len(grams) >= 3:
                    sparse = [
                        k
                        for k in sparse
                        if scores[k]["word_bm25"]
                        or scores[k]["context_embedding"]
                        or len(grams.intersection(korean_terms(titles[position[k]]))) >= 2
                    ]
            if opts.method not in {"full", "shortlist"} or not sparse:
                return sparse, "sparse" if sparse else "reject"
            needle = "".join(topic)
            if needle and any(needle in title for title in compact):
                return sparse, "literal"
            if model is None:
                model = Dense(opts.weights, opts.tokenizer)
            indices = range(len(pairs)) if opts.method == "full" else [position[k] for k in sparse]
            # Preserve the original four-title batch composition for dynamic INT8 quantization.
            for start in sorted({i // 4 * 4 for i in indices} - vectors.keys()):
                vectors[start] = model.embed(titles[start : start + 4])
            q = model.embed([query])[0]
            cosines = {k: float(vectors[position[k] // 4 * 4][position[k] % 4] @ q) for k in sparse}
            accepted = [k for k in sparse if cosines[k] >= 0.5]
            dense = sorted(accepted, key=lambda k: (-cosines[k], k))
            return rrf(accepted, dense), "dense"

        answers, routes, cold, warm = [], [], [], []
        for q, _, _ in panel["queries"]:
            for attempt in range(4):
                start = time.perf_counter_ns()
                result, route = rank(q)
                elapsed = (time.perf_counter_ns() - start) / 1e6
                if not attempt:
                    cold.append(elapsed)
                    answers.append(result[:5])
                    routes.append(route)
                else:
                    if result[:5] != answers[-1] or route != routes[-1]:
                        raise ValueError("Ranking changed across repeats")
                    warm.append(elapsed)
        return {
            "raw_score_sha256": digest_json(
                [score_titles(pairs, q) for q, _, _ in panel["queries"]]
            ),
            "input_and_labels_sha256": digest_json([pairs, panel["queries"]]),
            "title_count": len(pairs),
            "query_count": len(answers),
            "rejected": sum(not ids for ids in answers),
            **summary(panel["queries"], {"answers": answers}),
            "queries": [q for q, _, _ in panel["queries"]],
            "routes": routes,
            "top_five_ids": answers,
            "encoded_title_count": sum(len(batch) for batch in vectors.values()),
            "vector_bytes_in_session": sum(batch.nbytes for batch in vectors.values()),
            "first_pass_sum_ms": round(sum(cold), 3),
            "warm_p50_ms": round(statistics.median(warm), 3),
            "warm_p95_ms": round(sorted(warm)[math.ceil(0.95 * len(warm)) - 1], 3),
        }

    reports = {name: measure(panel) for name, panel in all_data.items()}
    return {"panels": reports, "peak_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}


def main(opts):
    if sys.platform != "darwin":
        raise ValueError("This RSS measurement profile requires macOS")
    source = "src/chiron/semantic_retrieval.py"
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        old = work / "old/chiron"
        old.mkdir(parents=True)
        (old / "__init__.py").touch()
        original = subprocess.check_output(["git", "-C", ROOT, "show", f"{BASE}:{source}"])
        (old / "semantic_retrieval.py").write_bytes(original)
        results = {}
        for method in METHODS:
            args = [
                sys.executable,
                __file__,
                "--method",
                method,
                "--source",
                old.parent if method == "baseline" else ROOT / "src",
                "--weights",
                opts.weights,
                "--tokenizer",
                opts.tokenizer,
            ]
            env = {k: os.environ[k] for k in ("PATH", "PYTHONPATH") if k in os.environ}
            env.update(HOME=tmp, TMPDIR=tmp, PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1")
            raw = subprocess.check_output(args, cwd=work, env=env, timeout=180)
            results[method] = json.loads(raw)
    historical = json.loads((HERE.parent / "results.json").read_bytes())["runs"]["adaptive"][
        "panels"
    ]
    for name, baseline in results["baseline"]["panels"].items():
        cached = results["cached"]["panels"][name]
        full = results["full"]["panels"][name]
        shortlist = results["shortlist"]["panels"][name]
        if baseline["raw_score_sha256"] != cached["raw_score_sha256"]:
            raise ValueError(f"Sparse score drift on {name}")
        if (
            full["top_five_ids"] != shortlist["top_five_ids"]
            or full["routes"] != shortlist["routes"]
        ):
            raise ValueError(f"Batch cache changed routing or ranks on {name}")
        if name in historical and full["top_five_ids"] != historical[name]["top_five_ids"]:
            raise ValueError(f"BGE reranker deviates from historical panel on {name}")
    result = {
        "baseline": BASE,
        "source_sha256": hashlib.sha256((ROOT / source).read_bytes()).hexdigest(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "frozen_panel_sha256": hashlib.sha256((HERE / "panel.json").read_bytes()).hexdigest(),
        "model": "Xenova/bge-m3 INT8 dense CPU, file digests checked by Dense, two threads",
        "weights_sha256": WEIGHTS_SHA256,
        "tokenizer_sha256": TOKENIZER_SHA256,
        "versions": {
            k: importlib.metadata.version(k) for k in ("onnxruntime", "tokenizers", "numpy")
        },
        "python": platform.python_version(),
        "platform": platform.platform(),
        "results": results,
    }
    opts.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--method", choices=METHODS)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    if args.method:
        print(json.dumps(run(args), ensure_ascii=False))
    else:
        main(args)
