"""Isolated, pinned multilingual sentence embedding experiment for ARM64 CPU."""

import hashlib
from pathlib import Path

REVISION = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
HASHES = {
    "tokenizer.json": "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
    "model_qint8_arm64.onnx": "783fea82d71a58179b830a4dbd2d58447e640609e98eedf9ffa12622d375a672",
}


def local_scorer(directory):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    ort.disable_telemetry_events()
    root = Path(directory).resolve(strict=True)
    for name, expected in HASHES.items():
        with (root / name).open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != expected:
                raise ValueError(f"Local model file digest mismatch: {name}")
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)
    tokenizer.enable_padding(pad_id=tokenizer.token_to_id("<pad>"), pad_token="<pad>")
    config = ort.SessionOptions()
    config.inter_op_num_threads = 1
    config.intra_op_num_threads = 1
    session = ort.InferenceSession(
        str(root / "model_qint8_arm64.onnx"),
        sess_options=config,
        providers=["CPUExecutionProvider"],
    )

    def score(query, documents):
        batch = tokenizer.encode_batch([query, *documents])
        ids = np.asarray([row.ids for row in batch], dtype=np.int64)
        mask = np.asarray([row.attention_mask for row in batch], dtype=np.int64)
        features = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        feed = {tensor.name: features[tensor.name] for tensor in session.get_inputs()}
        hidden = session.run(None, feed)[0]
        pooled = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1, keepdims=True)
        vectors = pooled / np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)
        return list(vectors[1:] @ vectors[0])

    return score
