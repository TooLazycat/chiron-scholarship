# P2 embeddings and Korean OCR on the M1

Measured on 2026-12-02 on a MacBook Air M1 with 8 GB RAM. Both candidates remain research-only. Raw observations include per-query IDs, elapsed times, OCR text, original text and bounding boxes. [Model results](bge-result.json) · [OCR automatic layout](ocr-result.json) · [OCR single block](ocr-single-block-result.json) · [Artifact and dependency fingerprints](provenance.json)

## BGE-M3 dense search

The CPU experiment used the Xenova INT8 ONNX conversion of BAAI/bge-m3, 1024-dimensional CLS vectors, L2 normalization and cosine similarity. No weights, thresholds or prompts were fitted to these queries. CHIRON fusion and dense search used the same titles, relevance labels, top-five limit and frozen RC1 scorer. Both rankers ran three timed searches per query. A second fresh process produced identical top-five IDs and metrics on both panels. [Frozen panel and scorer](../../prebuilder-oss/search/evaluate.py) · [Executable experiment](bge_study.py) · [Conversion and pooling instructions](https://huggingface.co/Xenova/bge-m3/tree/4de13258303883538bd53b696b452bf8099f0858)

| Frozen panel | Ranker | Recall@5 | NDCG@5 | Empty-gold queries returning a result | Query p50 / p95 |
| --- | --- | ---: | ---: | ---: | ---: |
| 134 public titles, 10 positive queries + 1 negative | CHIRON fusion | 0.8857 | 0.9237 | 0/1 | 7.48 / 7.87 ms |
| Same panel | BGE-M3 INT8 dense | 0.9357 | 1.0000 | 1/1 | 14.81 / 18.97 ms |
| 4 SNU titles, 4 positive queries + 1 negative | CHIRON fusion | 1.0000 | 1.0000 | 0/1 | 1.10 / 2.38 ms |
| Same panel | BGE-M3 INT8 dense | 1.0000 | 1.0000 | 1/1 | 17.57 / 20.09 ms |

Model plus tokenizer totals 586,777,351 bytes. Initializing both took 1.27 s. Embedding 134 titles took 5.58 s with a four-title batch and two CPU inference threads. The full comparison process peaked at 1,116,864,512 bytes of resident memory. Scores depend on the frozen public development panel. The four-title panel fits within K, so its recall is a weak discriminator. Dense search returned four or five suggestions even for an unrelated query. Eligibility and the team's independent 20 cases were outside this test. Sparse and multi-vector BGE-M3 outputs, full-precision BAAI weights, other hosts and uncapped long source documents are unmeasured.

## Korean OCR

Four deterministic PNG fixtures contained Korean headings, eligibility values, dates and numbers, one ruled table, and a blank negative control. Each original image passed through CHIRON's attachment entry point and returned `ATTACHMENT_OCR_REQUIRED`. Tesseract.js 7.0.0 used a local LSTM-only WASM core and the official `tessdata_fast/kor.traineddata`. Its compiled C++ API reports `5.1.0-288-g2a9c1`. This run does not establish results for the separately cataloged native Tesseract 5.5.5 binary. [Fixture generation and scoring](ocr_study.py) · [Offline worker](tesseract_worker.cjs) · [Korean model](https://github.com/tesseract-ocr/tessdata_fast/blob/87416418657359cb625c412a48b6e1d6d41c29bd/kor.traineddata)

| Page | Automatic layout, character edits / reference | Single block, character edits / reference | Correct value in source row, auto / single block |
| --- | ---: | ---: | ---: |
| Plain notice | 23 / 38 | 0 / 38 | 1/3 · 3/3 |
| Ruled table | 38 / 38 | 30 / 38 | 0/3 · 0/3 |
| Downsampled and blurred notice | 0 / 39 | 0 / 39 | 3/3 · 3/3 |
| Blank | No text | No text | No fields |
| Total | 61 / 115 (53.04%) | 30 / 115 (26.09%) | 4/9 · 6/9 |

The single-block run was an exploratory follow-up on the same fixtures. The different notice texts and layouts prevent an inference that downsampling improves recognition. Character error uses micro-averaged Levenshtein distance after NFC normalization and whitespace removal. Field correctness requires the full value on one detected line with its centre inside the reference row's text box. The two OCR processes peaked at 173,834,240 and 145,522,688 bytes, with 173 and 95 ms worker startup. The table lost all three critical values in both modes. No scanned-PDF, native CLI, real notice image or independent field-label evaluation was performed here.

## Isolation and provenance

The runners read public title fixtures and generated synthetic text only. We used separate temporary working, home and package directories on the network-restricted shell. The runtime only received a locally hashed tokenizer, model and PNGs. ONNX telemetry events were disabled before session creation. OCR caching was disabled with an explicitly local language directory. No models or third-party runtime packages are distributed here. The product dependency lock remains independent of these lab-only packages.

The model cards identify MIT licensing for the upstream model and conversion. Training corpora have individual source conditions. This evaluation redistributed neither weights nor training examples. We fetched wheels from PyPI, verified their publisher artifact digests, then unpacked them without running install hooks. ONNX Runtime 1.32.0 reports source build `fab30a4`, matching Microsoft's published commit. Tokenizers 0.23.3 used its local-file API. The managed research Python supplied NumPy 2.3.5 and packaging 26.4. FlatBuffers, protobuf and huggingface-hub were absent from this isolated import path. A normal pip installation resolves additional declared requirements. Pillow generated the OCR fixtures from a local system font. The OCR language blob, two WASM/JS core files and two wrapper entry files matched upstream Git blob IDs. [Upstream BGE](https://huggingface.co/BAAI/bge-m3) · [ONNX Runtime wheel](https://pypi.org/project/onnxruntime/1.32.0/#files) · [Microsoft build](https://www.nuget.org/packages/Microsoft.ML.OnnxRuntime/1.32.0) · [Tokenizers wheel](https://pypi.org/project/tokenizers/0.23.3/#files) · [WASM core](https://github.com/naptha/tesseract.js-core/tree/acffef2b66eb44a31df297e11d905f4b39001068)

A limited advisory check used PyPI release metadata and a GitHub Advisory Database code search at `9e40e0699e8026e7808100666a6ab174af78021a` for the four primary runtime package names. PyPI's ONNX Runtime 1.32.0 release listed no vulnerabilities. GHSA-83rx-c8cr-6j8q affects Tesseract.js below 1.0.19. GHSA-jrf5-f6jp-7vxc reports a tokenizer-loading issue in BPE on 0.23.1 and supplies no fixed range. This experiment used an immutable Unigram tokenizer. GHSA-226m-2jqq-4xgv concerns ONNX through 1.21.x. The database search does not establish transitive security clearance for a production installation. No product activation was approved. [Tesseract.js advisory](https://github.com/advisories/GHSA-83rx-c8cr-6j8q) · [Tokenizers record](https://github.com/advisories/GHSA-jrf5-f6jp-7vxc) · [ONNX record](https://github.com/advisories/GHSA-226m-2jqq-4xgv)

## Offline reproduction

With reviewed package versions and model files provisioned in an isolated environment, run these commands from this directory. The JSON files in this directory preserve the measured M1 run. Use fresh output paths for repeats. The OCR script takes a Node executable, a local directory containing `kor.traineddata`, and the fingerprinted system font. Set `NODE_PATH` to the isolated Node packages if they are outside normal module resolution.

```sh
TOKENIZERS_PARALLELISM=false VECLIB_MAXIMUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
  python bge_study.py /models/model_quantized.onnx /models/tokenizer.json /tmp/chiron-bge-repeat.json
python ocr_study.py /path/to/node /models /System/Library/Fonts/AppleSDGothicNeo.ttc /tmp/chiron-ocr-auto.json
python ocr_study.py /path/to/node /models /System/Library/Fonts/AppleSDGothicNeo.ttc /tmp/chiron-ocr-block.json --segmentation SINGLE_BLOCK
```
