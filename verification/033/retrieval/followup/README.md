# Adaptive title retrieval follow-up

The frozen product is `4a309ec`. The existing public development, SNU and Inha panels and the additional author-labelled synthetic panel are scored without tuning on the new labels. These are title-relevance tests. The synthetic “기상예보관” and English “surface treatment” include low-overlap relevant targets.

The lexical experiment removes a lone Hangul-bigram-only signal for a single Hangul topic with at least three distinct bigrams, when there is no whole-word or local-context evidence. A product change to rejection requires increased rejection with no lower recall or NDCG on any panel. The separate implementation optimization precomputes only the constant reference contexts and must preserve all scored IDs. The BGE experiment compares the same optional selective RRF route with full and on-demand title encoding. The on-demand variant makes no paid calls. Each panel starts with an empty title-vector cache scoped to that public corpus. Record the route, candidate IDs, agreement, latency, resident memory and title vectors encoded. No new model runtime is activated by this experiment.

## Results on macOS arm64

At `4a309ec`, the product recomputed the 18 fixed reference contexts for every query. The new implementation constructs them once at import. It still builds private and public title contexts from the current request. Across the three existing public panels, the new synthetic panel and a separate [ambiguity challenge](counterexample.json), all 52 queries produced identical raw component scores for every title. Median warm retrieval time on the 134-title public panel fell from 8.021 to 7.487 ms and on the 12-title Inha panel from 1.379 to 0.741 ms. Times are a single host observation, with three warm repeats per query.

| Panel (positive/negative) | Cached sparse Recall@5 / NDCG@5 / correct rejection | Bigram guard | Selective BGE, both forms |
|---|---|---|---|
| Public development (10/1) | .8857 / .9237 / 1 of 1 | .8857 / .9237 / 1 of 1 | .8857 / .9613 / 1 of 1 |
| SNU (4/1) | 1 / 1 / 1 of 1 | 1 / 1 / 1 of 1 | 1 / 1 / 1 of 1 |
| Inha (10/6) | 1 / 1 / 5 of 6 | 1 / 1 / 6 of 6 | 1 / 1 / 6 of 6 |
| Newly frozen synthetic (10/6) | .9 / .9 / 3 of 6 | .9 / .9 / 6 of 6 | .9 / .9 / 6 of 6 |
| Subsequent ambiguity challenge (2/2) | 1 / 1 / 0 of 2 | 0 / 0 / 2 of 2 | 1 / 1 / 2 of 2 |

The hard guard rejected “산악구조사” but also removed both legitimate single-bigram hits, “천문관측자” and “암석감정사”. It failed the adoption criterion. The candidate retains the sparse product policy. Optional BGE reranking recovered both positives and rejected both negatives on that diagnostic. All methods missed the English “surface treatment” query on a Korean notice when the sparse candidate list was empty.

The shortlist experiment uses the historical literal/no-evidence routes and cosine threshold of 0.5. On a dense route it encodes only four-title blocks that contain sparse candidates, retaining the original batch composition and padding for INT8 reproducibility. Full and on-demand indexing returned identical top-five IDs and routes for 52/52 queries, with exact agreement with the previous adaptive predictions on its 32 queries. The 134-title panel needed 94 vectors (385,024 bytes) versus 134 (548,864 bytes). The cumulative first visit for its eleven queries fell from 9.04 to 7.16 seconds. Warm median rose from 8.24 to 8.74 ms. Peak process RSS measured across all panels was 755 MiB with full encoding and 940 MiB with selective encoding. This run supports fewer title encodings and smaller vector storage for that panel. Process memory and warm latency did not improve. The short panels encoded every title in both strategies. The model and runtime remain optional research inputs.

The main [synthetic panel](panel.json) and adoption rule were committed before scoring. The subsequent four-case challenge was written after inspecting the first results and before executing the challenge. Each strategy ran in its own process using the same CPU model and tokenizer, with two ONNX intra-op threads and no external API. [Per-query ranks, routes, time, memory and digests](results.json) and [evaluator](evaluate_routes.py). For the model origin and weights, see the [pinned model provenance](../../../032-next/models/provenance.json). The evaluator reads the baseline source from commit `4a309ec`. Restore the [original Git history](../../../../checkpoints/v0.3.3/README.md#복원) and run the command from that repository root with the verified local CPython 3.12 research environment.

```sh
PYTHONPATH="$ORT_SITE" "$LAB_PYTHON" verification/033/retrieval/followup/evaluate_routes.py \
  --weights "$BGE_ONNX" --tokenizer "$BGE_TOKENIZER" --output /tmp/chiron-adaptive-repeat.json
```
