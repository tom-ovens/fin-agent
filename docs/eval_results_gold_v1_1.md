# Retrieval evaluation on gold-v1.1

Run on 2026-12-23. This report supersedes the numbers in
[`frozen_eval_baseline.md`](frozen_eval_baseline.md) and
[`retrieval_pilot_results.md`](retrieval_pilot_results.md); see "Why the earlier
numbers changed" below.

## Corpus

- AMF filings published since 2023-01-01 for the 11 companies of the Gold
  questions (plus filings already stored for other companies), re-downloaded with
  `finagent ingest-filings`, and indexed from scratch with the current chunker.
- 126,324 retrieval passages (122,192 unique texts), including ESEF annual reports.
- Gold: `data/eval/frozen_gold_v1_1.jsonl`, migrated from `gold-v1` by
  `finagent migrate-gold` (34 IDs kept, 106 mapped, 3 news IDs lost; all 25
  answerable questions keep Gold). The mapping is automatic and not yet reviewed:
  [`gold_migration_review.md`](gold_migration_review.md).

## Results (BM25 variants, no embeddings)

25 answerable questions, top 10 results, ticker and as-of filters applied.

| Corpus and metric | Variant | Hit@1 | Recall@5 | Recall@10 | MRR | nDCG@10 |
|---|---|---:|---:|---:|---:|---:|
| Old chunker, old metric | bm25 | 0.120 | 0.067 | 0.072 | 0.215 | 0.078 |
| Old chunker, old metric | period_rerank_multi | 0.160 | 0.067 | 0.076 | 0.245 | 0.085 |
| Old chunker, fixed metric | bm25 | 0.360 | 0.200 | 0.262 | 0.446 | 0.279 |
| Old chunker, fixed metric | multi_query_bm25 | 0.400 | 0.204 | 0.268 | 0.481 | 0.293 |
| Old chunker, fixed metric | period_rerank_multi | 0.440 | 0.212 | 0.268 | 0.503 | 0.299 |
| **Current chunker, gold-v1.1** | bm25 | 0.400 | 0.189 | 0.264 | 0.466 | 0.290 |
| **Current chunker, gold-v1.1** | multi_query_bm25 | 0.400 | 0.182 | 0.276 | 0.471 | 0.294 |
| **Current chunker, gold-v1.1** | period_rerank_bm25 | 0.400 | 0.194 | 0.264 | 0.468 | 0.292 |
| **Current chunker, gold-v1.1** | period_rerank_multi | 0.440 | 0.187 | 0.276 | 0.495 | 0.298 |

Filter violations: 0 for every row. The old-chunker rows use passages rebuilt with
the code at ba8ff88 from the same raw filings; 32 of their 143 Gold IDs (29
passages indexed later with the current chunker, and 3 news items no longer
stored) are absent there and count as missed.

## Reading the results

- **The metric fix matters more than any retrieval change.** On the same old
  corpus, resolving passage IDs to the parent IDs that rankings return triples
  Hit@1 (0.12 to 0.36) and Recall@5 (0.07 to 0.20).
- **The current chunker is not measurably better or worse than the old one**:
  Hit@1 0.40 against 0.36 for BM25 is one question out of 25.
- **Recall stays low by construction**: many questions have 5 to 20 relevant
  parent passages, so Recall@5 cannot exceed 5 divided by that number. Hit@1 and
  MRR are the more useful signals at this size.
- **Period reranking over multi-query BM25 is the best variant** (Hit@1 0.44,
  MRR about 0.50) under both chunkers, by a margin of one question.
- With 25 questions (6 in the test split), none of these differences is
  significant.

## Why the earlier numbers changed

1. **Metric:** `gold-v1` mixes parent IDs and passage IDs, while rankings return
   parent IDs only. 116 of 143 Gold IDs could never match, yet counted in the
   Recall denominator (decision 054).
2. **Mixed index:** `index-chunks` does not rebuild existing passages, so the
   index used to freeze `gold-v1` mixed old-chunker passages with passages added
   later by the current chunker. That index cannot be rebuilt exactly; the old
   frozen baseline (Hit@1 0.28) is therefore not reproducible (decision 055).
3. **Dense coverage:** earlier dense-large results used vectors for Gold
   documents plus a 500-passage random sample only, so the relevant passages were
   among very few candidates. Those scores (Hit@1 0.77) were optimistic and are
   withdrawn.

## Not yet run

- Dense and hybrid variants with `text-embedding-3-small` on the full corpus
  (estimate: 122,192 texts, about 40.8M tokens, about $0.82 at the built-in
  rate). Run `uv run finagent embed-chunks --model text-embedding-3-small
  --confirm-estimate`, then `uv run finagent evaluate-gold --gold-file
  data/eval/frozen_gold_v1_1.jsonl`.
- Answer-level evaluation: `uv run finagent evaluate-answers --judge` (estimate
  only), then add `--confirm-paid`.
