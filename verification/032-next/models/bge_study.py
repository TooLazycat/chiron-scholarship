"""Offline comparison on the frozen RC1 title panels. Uses only local reviewed artifacts."""

import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import resource
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "verification/prebuilder-oss/search"))
sys.path.insert(0, str(ROOT / "src"))
from evaluate import backend, panels, summary  # noqa: E402

WEIGHTS_SHA256 = "0826f8c1ab9edf1801db86c61919d4d108e8bfc0b809ec823ad366882ff0b77d"
TOKENIZER_SHA256 = "6710678b12670bc442b99edc952c4d996ae309a7020c1fa0096dd245c2faf790"


def verify(path, expected):
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != expected:
            raise ValueError(f"Unexpected fingerprint for {path.name}")
    return path.stat().st_size


def evaluate_queries(score, queries):
    durations, results = [], []
    for query, category, _ in queries:
        repeated = []
        for _ in range(3):
            start = time.perf_counter_ns()
            repeated.append(score(query, category)[:5])
            durations.append((time.perf_counter_ns() - start) / 1e6)
        if repeated.count(repeated[0]) != len(repeated):
            raise ValueError("Rank changed on repeat")
        results.append(repeated[0])
    return {
        **summary(queries, {"answers": results}),
        "top_five_ids": results,
        "query_p50_ms": round(statistics.median(durations), 3),
        "query_p95_ms": round(sorted(durations)[math.ceil(0.95 * len(durations)) - 1], 3),
    }


def run(weights, tokenizer_path):
    model_size = verify(weights, WEIGHTS_SHA256)
    tokenizer_size = verify(tokenizer_path, TOKENIZER_SHA256)
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    ort.disable_telemetry_events()
    start = time.perf_counter_ns()
    config = ort.SessionOptions()
    config.intra_op_num_threads = 2
    config.inter_op_num_threads = 1
    config.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    runtime = ort.InferenceSession(str(weights), config, providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.enable_truncation(max_length=128)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    startup_ms = (time.perf_counter_ns() - start) / 1e6

    def embed(texts):
        batch = tokenizer.encode_batch(texts)
        # The XLM-R encoder uses <s> as its initial classification token.
        if any(row.ids[0] != 0 for row in batch):
            raise ValueError("Unexpected model tokenizer")
        inputs = {
            "input_ids": np.asarray([row.ids for row in batch], dtype=np.int64),
            "attention_mask": np.asarray([row.attention_mask for row in batch], dtype=np.int64),
        }
        state = runtime.run(["last_hidden_state"], inputs)[0][:, 0, :]
        if state.shape != (len(texts), 1024) or not np.isfinite(state).all():
            raise ValueError("Invalid CLS embedding")
        return state / np.linalg.norm(state, axis=1, keepdims=True)

    output = {}
    for name, panel in panels().items():
        rows = panel["rows"]
        queries = panel["queries"]
        start = time.perf_counter_ns()
        titles = [row[1] for row in rows]
        vectors = np.concatenate([embed(titles[i : i + 4]) for i in range(0, len(rows), 4)])
        build_ms = (time.perf_counter_ns() - start) / 1e6
        keys = [row[0] for row in rows]

        def dense(query, _category, *, vectors=vectors, keys=keys):
            similarities = vectors @ embed([query])[0]
            return [
                key
                for key, _ in sorted(
                    zip(keys, similarities, strict=True), key=lambda pair: (-pair[1], pair[0])
                )
            ]

        fusion, _ = backend("fusion", rows, None)
        output[name] = {
            "corpus_sha256": panel["corpus_sha256"],
            "titles": len(rows),
            "positive_queries": sum(bool(positives) for _, _, positives in queries),
            "negative_queries": sum(not positives for _, _, positives in queries),
            "embedding_index_build_ms": round(build_ms, 3),
            "embedding_index_bytes": vectors.nbytes,
            "bge_m3_dense_int8": evaluate_queries(dense, queries),
            "chiron_fusion": evaluate_queries(fusion, queries),
        }
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return {
        "study": "Frozen public title panels; dense cosine retrieval, no thresholds or tuning",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "versions": {
            key: importlib.metadata.version(key) for key in ("onnxruntime", "tokenizers", "numpy")
        },
        "model_sha256": WEIGHTS_SHA256,
        "model_bytes": model_size,
        "tokenizer_sha256": TOKENIZER_SHA256,
        "tokenizer_bytes": tokenizer_size,
        "session_and_tokenizer_setup_ms": round(startup_ms, 3),
        "peak_process_rss_bytes": peak * (1024 if sys.platform == "linux" else 1),
        "panels": output,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weights", type=Path)
    parser.add_argument("tokenizer", type=Path)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    args.result.write_text(json.dumps(run(args.weights, args.tokenizer), indent=2) + "\n")
