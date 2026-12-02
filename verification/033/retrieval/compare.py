"""Compare actual sparse, dense and routed title rankers with frozen labels in isolated workers."""

import argparse
import hashlib
import json
import math
import os
import platform
import resource
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
BASE = "951d887eadee9b90a6a8ff8401e2c6f641de1a65"
TRANSFER = "8c48f3c6ff06defa2bdd9d7f59522f89c349d021b9192d8aeb66ae3b43086b17"
METHODS = (
    "overlap_031",
    "fts5_words",
    "fts5_korean",
    "kiwi_fts5",
    "local_context",
    "fusion_032",
    "topic_fusion",
    "dense",
    "rrf",
    "adaptive",
)
sys.path.insert(0, str(ROOT / "verification/prebuilder-oss/search"))
sys.path.insert(0, str(ROOT / "verification/032-next/models"))
from bge_study import TOKENIZER_SHA256, WEIGHTS_SHA256, verify  # noqa: E402
from evaluate import KIWI_PACKAGES, backend, ordered, panels, summary  # noqa: E402


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def digest_json(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def all_panels():
    collection = panels()
    path = HERE / "transfer.json"
    if sha(path) != TRANSFER:
        raise ValueError("Fresh panel fingerprint changed")
    fresh = json.loads(path.read_bytes())
    collection["fresh_public_titles"] = {
        "rows": [(r["id"], r["title"], "academic") for r in fresh["notices"]],
        "queries": [(q["query"], "", q["relevant"]) for q in fresh["queries"]],
        "corpus_sha256": TRANSFER,
    }
    return collection


class Dense:
    def __init__(self, weights, tokenizer):
        verify(weights, WEIGHTS_SHA256)
        verify(tokenizer, TOKENIZER_SHA256)
        import onnxruntime as ort
        from tokenizers import Tokenizer

        ort.disable_telemetry_events()
        config = ort.SessionOptions()
        config.intra_op_num_threads = 2
        config.inter_op_num_threads = 1
        config.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        self.runtime = ort.InferenceSession(
            str(weights), config, providers=["CPUExecutionProvider"]
        )
        self.tokenizer = Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(pad_id=1, pad_token="<pad>")

    def embed(self, text):
        import numpy as np

        batch = self.tokenizer.encode_batch(text)
        if any(row.ids[0] != 0 for row in batch):
            raise ValueError("Unexpected CLS token")
        inputs = {
            "input_ids": np.asarray([row.ids for row in batch], dtype=np.int64),
            "attention_mask": np.asarray([row.attention_mask for row in batch], dtype=np.int64),
        }
        vectors = self.runtime.run(["last_hidden_state"], inputs)[0][:, 0, :]
        if vectors.shape != (len(text), 1024) or not np.isfinite(vectors).all():
            raise ValueError("Unexpected embedding shape or values")
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def rrf(sparse, dense):
    scores = Counter()
    for ranking in (sparse, dense):
        for rank, key in enumerate(ranking, 1):
            scores[key] += 1 / (60 + rank)
    return ordered(scores)


def study(opts):
    sys.path.insert(0, str(opts.source))
    if opts.kiwi and opts.method == "kiwi_fts5":
        sys.path.insert(0, str(opts.kiwi))
    from chiron.semantic_retrieval import BOILERPLATE, score_titles, words

    model = None

    def measure(panel):
        rows, queries = panel["rows"], panel["queries"]
        pairs = [(r[0], r[1]) for r in rows]
        ids = [key for key, _ in pairs]
        titles = [title for _, title in pairs]
        compact = ["".join(words(t)) for t in titles]
        start = time.perf_counter()
        vectors = None
        index = {}
        if opts.method not in {"dense", "rrf", "adaptive"}:
            method = "fusion" if opts.method in {"fusion_032", "topic_fusion"} else opts.method
            score, index = backend(method, rows, Path.cwd())

        def rank(query, category):
            nonlocal model, vectors
            if opts.method not in {"dense", "rrf", "adaptive"}:
                return score(query, category), "sparse"
            sparse = []
            if opts.method != "dense":
                sparse = ordered({k: v["fusion"] for k, v in score_titles(pairs, query).items()})
                if opts.method == "adaptive":
                    needle = "".join(w for w in words(query) if w not in BOILERPLATE)
                    if not sparse:
                        return [], "no_sparse_evidence"
                    if needle and any(needle in title for title in compact):
                        return sparse, "literal"
            if model is None:
                model = Dense(opts.weights, opts.tokenizer)
            if vectors is None:
                import numpy as np

                vectors = np.concatenate(
                    [model.embed(titles[i : i + 4]) for i in range(0, len(titles), 4)]
                )
            cosines = dict(zip(ids, vectors @ model.embed([query])[0], strict=True))
            dense = sorted(ids, key=lambda k: (-cosines[k], k))
            if opts.method == "dense":
                return dense, "dense"
            if opts.method == "rrf":
                return rrf(sparse, dense), "dense"
            # Compare only documents returned by the sparse stage. A fixed cosine
            # threshold is exploratory: no fresh labels are used for calibration.
            supported = set(sparse)
            dense = [k for k in dense if k in supported and cosines[k] >= 0.5]
            dense_set = set(dense)
            return rrf([k for k in sparse if k in dense_set], dense), "dense"

        setup_ms = (time.perf_counter() - start) * 1000
        answers, timings, routes, first_pass = [], [], [], []
        for query, category, _ in queries:
            repeats = []
            for i in range(3):
                start = time.perf_counter_ns()
                pred, route = rank(query, category)
                elapsed = (time.perf_counter_ns() - start) / 1e6
                if i == 0:
                    first_pass.append(round(elapsed, 3))
                else:
                    timings.append(elapsed)
                repeats.append(pred[:5])
            if not repeats[0] == repeats[1] == repeats[2]:
                raise ValueError("Repeated ranks differ")
            answers.append(repeats[0])
            routes.append(route)
        positive = [
            (set(gold), ids) for (_, _, gold), ids in zip(queries, answers, strict=True) if gold
        ]
        return {
            "title_count": len(rows),
            "positive": len(positive),
            "negative": len(queries) - len(positive),
            **summary(queries, {"answers": answers}),
            "precision_at_5": round(
                statistics.mean(len(gold.intersection(pred)) / 5 for gold, pred in positive), 4
            ),
            "queries": [q for q, _, _ in queries],
            "routes": routes,
            "top_five_ids": answers,
            "first_pass_ms": first_pass,
            "setup_ms": round(setup_ms, 3),
            "warm_p50_ms": round(statistics.median(timings), 3),
            "warm_p95_ms": round(sorted(timings)[math.ceil(0.95 * len(timings)) - 1], 3),
            "corpus_sha256": panel["corpus_sha256"],
            "input_sha256": digest_json([rows, [(q, c) for q, c, _ in queries]]),
            "gold_sha256": digest_json([sorted(g) for _, _, g in queries]),
            "index_bytes": int(vectors.nbytes) if vectors is not None else index.get("index_bytes"),
        }

    return {
        "method": opts.method,
        "panels": {name: measure(panel) for name, panel in all_panels().items()},
        "peak_worker_rss_bytes": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        * (1024 if sys.platform == "linux" else 1),
    }


def main(opts):
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        base = folder / "baseline" / "chiron"
        base.mkdir(parents=True)
        (base / "__init__.py").touch()
        original = subprocess.check_output(
            ["git", "-C", ROOT, "show", f"{BASE}:src/chiron/semantic_retrieval.py"]
        )
        (base / "semantic_retrieval.py").write_bytes(original)
        child_env = {
            "HOME": tmp,
            "TMPDIR": tmp,
            "XDG_CACHE_HOME": tmp,
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PATH": os.defpath,
            "PYTHONPATH": os.environ.get("PYTHONPATH", ""),
        }
        traces = {}
        for method in METHODS:
            command = [
                sys.executable,
                __file__,
                "--method",
                method,
                "--source",
                str(base.parent if method == "fusion_032" else ROOT / "src"),
            ]
            for arg in ("kiwi", "weights", "tokenizer"):
                command.extend(["--" + arg, str(getattr(opts, arg))])
            child = subprocess.run(
                command,
                cwd=tmp,
                env=child_env,
                capture_output=True,
                check=True,
                text=True,
                timeout=180,
            )
            traces[method] = json.loads(child.stdout)
    result = {
        "baseline": BASE,
        "runner_sha256": sha(Path(__file__)),
        "historical_evaluator_sha256": sha(ROOT / "verification/prebuilder-oss/search/evaluate.py"),
        "kiwi_input_archives_sha256": KIWI_PACKAGES,
        "sqlite_version": sqlite3.sqlite_version,
        "fresh_panel_sha256": TRANSFER,
        "source_sha256": sha(ROOT / "src/chiron/semantic_retrieval.py"),
        "observed_at": datetime.now(UTC).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "model_and_tokenizer_sha256": [WEIGHTS_SHA256, TOKENIZER_SHA256],
        "model_runtime_versions": {
            key: metadata.version(key) for key in ("onnxruntime", "tokenizers", "numpy")
        },
        "model_scope": "CPU dense CLS, 128 tokens, pinned Xenova INT8; zero paid calls",
        "runs": traces,
    }
    opts.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kiwi", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--tokenizer", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--method", choices=METHODS)
    parser.add_argument("--source", type=Path)
    opts = parser.parse_args()
    if opts.method:
        print(json.dumps(study(opts), ensure_ascii=False))
    else:
        if sys.platform != "darwin" or not opts.output:
            parser.error("This profile runs on macOS with an output path")
        main(opts)
