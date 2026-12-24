# Retrieval pilot results

> **Superseded (2026-12-23).** These numbers were computed with a Gold-matching
> bug and on an index that mixed two chunker versions. See
> [`eval_results_gold_v1_1.md`](eval_results_gold_v1_1.md).

This report uses the full indexed corpus, not the 30-document sample.
The 30 pilot labels remain `reviewed: false`; results show no significance.

## Embedding usage

- `text-embedding-3-small`: 9,155,446 API-reported prompt tokens including 30 pilot queries.
- `text-embedding-3-large`: 174,353 API-reported prompt tokens including 30 pilot queries.
- Actual spend estimate by API-reported usage: $0.2058 (small $0.1831 + large $0.0227).

## Full-corpus coverage

- 30,900 retrieval chunks and 31,419 source aliases.
- 28 of 28 non-empty pilot gold IDs are present in the indexed corpus.
- The 30 documents staged as PDFs and the five local ESEF packages were included
  as `results_pdf` and `annual_report_esef`.
- The 38 deferred AMF attachments remain unprocessed. Signature inspection found
  37 ESEF candidates and 1 non-ESEF ZIP; extracting them would require a package
  format/content pass and, for the ESEF candidates, main-XHTML extraction.

## Overall metrics

| Variant | Hit@1 | Recall@5 | Recall@10 | MRR | Filter violations |
|---|---:|---:|---:|---:|---:|
| bm25 | 0.308 | 0.596 | 0.654 | 0.426 | 0 |
| dense_small | 0.231 | 0.462 | 0.538 | 0.333 | 0 |
| dense_large | 0.769 | 0.981 | 1.000 | 0.875 | 0 |
| hybrid_small | 0.346 | 0.538 | 0.654 | 0.448 | 0 |
| hybrid_large | 0.769 | 0.942 | 0.981 | 0.847 | 0 |

## By question type

| Segment | n | Hit@1 | Recall@5 | Recall@10 | MRR |
|---|---:|---:|---:|---:|---:|
| bm25 / cross_language | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| dense_small / cross_language | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| dense_large / cross_language | 4 | 0.500 | 1.000 | 1.000 | 0.688 |
| hybrid_small / cross_language | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| hybrid_large / cross_language | 4 | 0.500 | 0.750 | 1.000 | 0.586 |
| bm25 / exact_term | 5 | 0.600 | 0.800 | 0.800 | 0.700 |
| dense_small / exact_term | 5 | 0.200 | 0.600 | 0.800 | 0.395 |
| dense_large / exact_term | 5 | 0.800 | 1.000 | 1.000 | 0.900 |
| hybrid_small / exact_term | 5 | 0.400 | 0.800 | 0.800 | 0.600 |
| hybrid_large / exact_term | 5 | 0.800 | 1.000 | 1.000 | 0.867 |
| bm25 / multi_chunk | 2 | 0.000 | 0.250 | 0.500 | 0.250 |
| dense_small / multi_chunk | 2 | 0.000 | 0.500 | 0.500 | 0.250 |
| dense_large / multi_chunk | 2 | 0.500 | 0.750 | 1.000 | 0.750 |
| hybrid_small / multi_chunk | 2 | 0.000 | 0.500 | 0.500 | 0.250 |
| hybrid_large / multi_chunk | 2 | 0.500 | 0.750 | 0.750 | 0.750 |
| bm25 / news_event | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| dense_small / news_event | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| dense_large / news_event | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| hybrid_small / news_event | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| hybrid_large / news_event | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| bm25 / numeric_lookup | 8 | 0.000 | 0.625 | 0.750 | 0.229 |
| dense_small / numeric_lookup | 8 | 0.125 | 0.500 | 0.500 | 0.260 |
| dense_large / numeric_lookup | 8 | 0.750 | 1.000 | 1.000 | 0.875 |
| hybrid_small / numeric_lookup | 8 | 0.375 | 0.500 | 0.750 | 0.438 |
| hybrid_large / numeric_lookup | 8 | 0.750 | 1.000 | 1.000 | 0.854 |
| bm25 / paraphrase | 3 | 0.667 | 0.667 | 0.667 | 0.667 |
| dense_small / paraphrase | 3 | 0.333 | 0.333 | 0.667 | 0.370 |
| dense_large / paraphrase | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| hybrid_small / paraphrase | 3 | 0.333 | 0.667 | 0.667 | 0.500 |
| hybrid_large / paraphrase | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| bm25 / ticker_filtered | 1 | 0.000 | 1.000 | 1.000 | 0.250 |
| dense_small / ticker_filtered | 1 | 0.000 | 0.000 | 0.000 | 0.000 |
| dense_large / ticker_filtered | 1 | 1.000 | 1.000 | 1.000 | 1.000 |
| hybrid_small / ticker_filtered | 1 | 0.000 | 0.000 | 1.000 | 0.143 |
| hybrid_large / ticker_filtered | 1 | 1.000 | 1.000 | 1.000 | 1.000 |

## By language

| Segment | n | Hit@1 | Recall@5 | Recall@10 | MRR |
|---|---:|---:|---:|---:|---:|
| bm25 / en | 12 | 0.250 | 0.708 | 0.833 | 0.451 |
| dense_small / en | 12 | 0.250 | 0.500 | 0.583 | 0.373 |
| dense_large / en | 12 | 0.667 | 1.000 | 1.000 | 0.833 |
| hybrid_small / en | 12 | 0.250 | 0.583 | 0.833 | 0.429 |
| hybrid_large / en | 12 | 0.833 | 1.000 | 1.000 | 0.878 |
| bm25 / fr | 14 | 0.357 | 0.500 | 0.500 | 0.405 |
| dense_small / fr | 14 | 0.214 | 0.429 | 0.500 | 0.300 |
| dense_large / fr | 14 | 0.857 | 0.964 | 1.000 | 0.911 |
| hybrid_small / fr | 14 | 0.429 | 0.500 | 0.500 | 0.464 |
| hybrid_large / fr | 14 | 0.714 | 0.893 | 0.964 | 0.820 |

## Abstention

Four questions have empty gold lists. See [eval_failure_review.md](eval_failure_review.md) for top scores and ranks.

A proposed first threshold rule is: abstain only when the top dense score and
top RRF score are both below a calibrated percentile threshold and no BM25
top-10 exact entity match exists. Calibrate it only after gold-label review;
do not implement it from this 30-question draft set.

## Open questions

- The 30 labels and gold IDs require manual review.
- Dense-large evidence is limited to gold documents and a deterministic random sample.
- No reranker was run.