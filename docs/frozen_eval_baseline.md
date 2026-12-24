# Frozen RAG evaluation baseline

> **Superseded (2026-12-23).** These numbers were computed with a Gold-matching
> bug and on an index that mixed two chunker versions. See
> [`eval_results_gold_v1_1.md`](eval_results_gold_v1_1.md).

## Frozen set

- Version: `gold-v1`
- Source: 30 reviewed Pilot questions.
- `pilot-04` excluded by owner decision.
- 29 questions frozen.
- 25 answerable questions.
- 4 abstention/date-bound questions.
- Fixed split: `dev` and `test` fields are stored in `data/eval/frozen_gold_v1.jsonl`.

This is a small seed baseline, not a 200-question held-out benchmark.

## Cached-only results

The result was generated with `uv run finagent evaluate-gold --include-dense --limit 10`.

| Variant | n | Hit@1 | Recall@5 | Recall@10 | MRR | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| bm25 | 25 | 0.280 | 0.117 | 0.122 | 0.355 | 0.144 |
| multi_query_bm25 | 25 | 0.280 | 0.114 | 0.122 | 0.336 | 0.139 |
| multi_query_hybrid | 25 | 0.080 | 0.064 | 0.064 | 0.103 | 0.064 |
| period_rerank_bm25 | 25 | 0.280 | 0.117 | 0.122 | 0.366 | 0.146 |
| period_rerank_multi | 25 | 0.280 | 0.117 | 0.122 | 0.344 | 0.141 |
| period_rerank_hybrid | 25 | 0.080 | 0.064 | 0.064 | 0.103 | 0.064 |

Filter violations: 0 for all variants.

## Frozen split results

The split is 19 dev and 6 test answerable questions.

| Split | bm25 Hit@1 | bm25 MRR | period rerank BM25 Hit@1 | period rerank BM25 MRR |
|---|---:|---:|---:|---:|
| dev | 0.316 | 0.397 | 0.316 | 0.411 |
| test | 0.167 | 0.222 | 0.167 | 0.222 |

## Interpretation

- BM25 is the strongest cached baseline.
- Multi-query BM25 does not improve this small frozen set.
- Hybrid is weak because dense corpus coverage is incomplete.
- Period reranking improves BM25 MRR and nDCG slightly, but reranking alone does not solve chunk selection.
- Recall@5 and Recall@10 are very sensitive to exact accepted Gold passage expansion and should remain provisional.

## Next corpus work

1. Embed one shared company/year corpus for both dense models.
2. Add dense coverage for every chunk in the selected evaluation corpus.
3. Improve chunking for tables, period headers and split passages.
4. Build a reranker test set using the frozen accepted/rejected labels.
5. Expand the set toward 200 questions while preserving separate dev and test splits.
