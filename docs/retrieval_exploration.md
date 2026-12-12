# Phase 4: retrieval exploration

## Scope and status

This is an exploration report based on the files currently stored locally. No production retrieval index was built, no package was installed, no embedding or reranker model was downloaded, and no hosted API was called. The exploration spend is **$0**.

The 30 draft questions are in `data/eval/pilot_questions.jsonl`. Every question has `reviewed: false`; gold IDs were checked against the stored corpus and the non-empty gold IDs are present. These are draft labels, not manually verified ground truth.

## 1. Corpus audit

### Inventory

| Source / record type | Documents or records | Stored chunks | Year observed | Notes |
|---|---:|---:|---|---|
| AMF / InfoFinanciere results releases | 261 | 5,130 | 2026 | All from the current `info_financiere` corpus |
| AMF / InfoFinanciere half-year reports | 71 | 4,416 | 2026 | |
| AMF / InfoFinanciere registration documents | 108 | 94 | 2026 | Most have no extracted text chunks |
| AMF / InfoFinanciere annual reports | 2 | 1 | 2026 | |
| **AMF total** | **442** | **9,641** | **2026** | 404 attachments extracted; 38 deferred (25 ZIP, 13 XBRI) |
| News | 25 | 0 stored chunks | 2026 | 23 press items, 2 regulatory; title and description are available |
| Manually staged earnings PDFs | 5 | 0 stored chunks | 2025 | Listed below; not in the filings/chunks Parquet tables |
| SEC corpus | 0 | 0 | — | No separate SEC filing records/files found in the stored corpus |

The five staged PDFs are `air_liquide_earnings_h1_2025.pdf`, `bnp_paribas_earnings_q3_2025.pdf`, `lvmh_earnings_h1_2025.pdf`, `sanofi_earnings_q2_2025.pdf`, and `totalenergies_earnings_q4_2025.pdf`. They have not been included in the retrieval measurements or chunking pilot. A filing announcement mentioning a Form 20-F is still an AMF/InfoFinanciere record, not a separate SEC corpus item.

### Language and year

Language is not stored on filing chunks. A lightweight French/English vocabulary heuristic was applied to chunk text; document language is the majority chunk label, with title text used where needed. This is a rough audit classification, not a language model result.

| Corpus item | French | English | Uncertain | Total |
|---|---:|---:|---:|---:|
| Filing chunks | 6,040 | 3,318 | 283 | 9,641 |
| Filing records, majority/title heuristic | 218 | 189 | 35 | 442 |
| News records, source metadata | 25 | 0 | 0 | 25 |
| Staged earnings PDFs | Not classified | Not classified | Not classified | 5 |

The AMF filings and news records observed here are all dated 2026; the five separate earnings PDFs are 2025. No filing-chunk language field exists today. News has `language=fr` explicitly.

### Filing and chunk counts by ticker

| Ticker | Filings | Chunks | FR | EN | Uncertain |
|---|---:|---:|---:|---:|---:|
| AC.PA | 10 | 142 | 103 | 32 | 7 |
| ACA.PA | 12 | 467 | 298 | 157 | 12 |
| AI.PA | 11 | 176 | 128 | 46 | 2 |
| BN.PA | 6 | 36 | 20 | 16 | 0 |
| BNP.PA | 20 | 305 | 183 | 113 | 9 |
| BVI.PA | 12 | 245 | 111 | 128 | 6 |
| CA.PA | 5 | 212 | 210 | 0 | 2 |
| CAP.PA | 8 | 90 | 66 | 21 | 3 |
| CS.PA | 11 | 392 | 193 | 182 | 17 |
| DG.PA | 17 | 666 | 334 | 320 | 12 |
| DSY.PA | 16 | 312 | 216 | 94 | 2 |
| EL.PA | 23 | 391 | 244 | 140 | 7 |
| EN.PA | 11 | 246 | 178 | 66 | 2 |
| ENGI.PA | 13 | 314 | 238 | 59 | 17 |
| ENX.PA | 6 | 114 | 1 | 108 | 5 |
| ERF.PA | 4 | 87 | 0 | 81 | 6 |
| FGR.PA | 12 | 116 | 73 | 40 | 3 |
| GLE.PA | 17 | 229 | 115 | 112 | 2 |
| HO.PA | 15 | 320 | 198 | 109 | 13 |
| KER.PA | 13 | 215 | 149 | 56 | 10 |
| LR.PA | 13 | 390 | 315 | 65 | 10 |
| MC.PA | 6 | 156 | 133 | 19 | 4 |
| ML.PA | 13 | 370 | 312 | 32 | 26 |
| OR.PA | 12 | 219 | 153 | 56 | 10 |
| ORA.PA | 14 | 134 | 67 | 67 | 0 |
| PUB.PA | 11 | 209 | 145 | 60 | 4 |
| RI.PA | 12 | 170 | 132 | 31 | 7 |
| RMS.PA | 12 | 199 | 92 | 89 | 18 |
| RNO.PA | 11 | 258 | 129 | 119 | 10 |
| SAF.PA | 9 | 213 | 175 | 35 | 3 |
| SAN.PA | 17 | 345 | 327 | 12 | 6 |
| SGO.PA | 14 | 387 | 243 | 134 | 10 |
| STMPA.PA | 19 | 193 | 109 | 82 | 2 |
| SU.PA | 15 | 433 | 340 | 84 | 9 |
| TTE.PA | 6 | 400 | 244 | 144 | 12 |
| URW.PA | 7 | 365 | 2 | 358 | 5 |
| VIE.PA | 9 | 125 | 64 | 51 | 10 |

The ticker counts sum to 442 filings and 9,641 chunks. The language split is heuristic and should not be used as authoritative metadata.

### Text length and quality

Character counts are for the existing 9,641 page-level chunks. Token estimates use the rough `characters / 4` conversion; they are not tokenizer counts.

| Percentile | Characters | Estimated tokens |
|---|---:|---:|
| p0 | 0 | 0 |
| p25 | 1,509 | 377 |
| p50 | 2,722 | 681 |
| p75 | 3,593 | 898 |
| p90 | 3,913 | 978 |
| p95 | 3,969 | 992 |
| p99 | 3,998 | 1,000 |
| Maximum | 4,000 | 1,000 |

There are 38 empty chunks, 241 under 100 characters, 826 under 500 characters, and 88 marked `low_text`. A separate count found 160 chunks with fewer than 40 non-whitespace characters; extraction status is assigned at page level, so the two measures are not identical.

Repeated normalized text occurs in 1,112 groups containing 2,378 rows. Common repeats include cover headings and legal language. Keyword searches found “Avertissement” in 77 chunks, “forward-looking statements” in 97, and “risk factors” in 65. These are candidates for boilerplate review, not proof that entire pages should be removed. No U+FFFD replacement characters or `Ã` mojibake markers were found. Some valid accented `Â` characters and typographic ligatures occur.

PDF tables are flattened into whitespace-aligned text rather than preserved as structured rows and columns. The text may remain readable, but the relationship between headings and values can be lost, especially when a passage boundary splits a table. No table is silently discarded in the proposed approach: retain its text, page and locator, and flag difficult tables for review.

### Existing chunk metadata

| Field | Status | Notes |
|---|---|---|
| Document ID | Present | `filing_id` |
| Ticker | Present | |
| ISIN | Missing | Can be joined from the parent filing record |
| Document type | Present | |
| Publication date | Present | `published_at` |
| Page | Present | `page_number` |
| Page label | Mostly missing | Null on 8,351 chunks |
| Reporting period | Partial | Null on 1,741 chunks |
| Source URL | Present | |
| Language | Missing | Heuristic audit labels above are not persisted |
| Content hash | Present, but document-level | This is the attachment hash, not a per-chunk hash |
| Source provider | Missing on chunk | Can be joined from filing metadata |

### Shared attachment hashes and news deduplication

Nine attachment hashes are each shared by two filing records (18 records total). All nine pairs were byte-compared and are exact duplicate attachments:

| Issuer | Filing IDs sharing the attachment |
|---|---|
| EssilorLuxottica | `MKW:117170_20261009` / `MKW:137170_20261009` |
| EssilorLuxottica | `MKW:112574_20260202` / `MKW:132574_20260202` |
| EssilorLuxottica | `MKW:115200_20260410` / `MKW:135200_20260410` |
| EssilorLuxottica | `MKW:113090_20260716` / `MKW:133090_20260716` |
| Saint-Gobain | `ECO:082850_20260730` / `116:640295_20260730` |
| Schneider Electric | `298:640083_20260730` / `298:640338_20260731` |
| Dassault Systèmes | `105:638855_20260723` / `105:639359_20260727` |
| Orange | `177:622708_20260402` / `177:622727_20260402` |
| Crédit Agricole | `305:621299_20260327` / `305:621392_20260327` |

Seven pairs have extracted chunks: 456 rows correspond to 228 duplicated page/chunk texts. The two registration-document pairs have no extracted chunks. Indexing both copies would give duplicate passages extra ranking weight and could return the same evidence twice. Recommended handling: deduplicate exact attachment/page/chunk content for ranking, but preserve all filing IDs, URLs, dates and ticker metadata as citation/filter aliases. Do not globally deduplicate only by text: repeated boilerplate can belong to distinct documents and citation contexts.

News dedup state: all 25 normalized URLs and title hashes are unique; two rows have non-empty `duplicate_sources`. The current ingestion has therefore retained two known duplicate-source relationships, but no duplicate normalized URL/title hash pairs are present in the stored rows. Future dedup should continue to preserve provenance aliases rather than discard source records.

## 2. Chunking comparison

The deterministic sample contains 30 filing documents: 10 results releases, 10 half-year reports, 9 registration documents and 1 annual report. The alternative passage splitter used paragraph/sentence boundaries, a target of about 1,600 characters (~400 rough tokens), and 200 characters of overlap. Headings were retained when encountered but recognition was heuristic.

| Chunking | Chunks | p50 chars (~tokens) | p95 chars (~tokens) | Max chars (~tokens) | Chunks over 512 estimated tokens | Chunks over model limit |
|---|---:|---:|---:|---:|---:|---:|
| Existing page chunks | 709 | 2,444 (~611) | 3,979 (~995) | 4,000 (~1,000) | 406 | 0 |
| Passage prototype | 1,432 | 1,336 (~334) | 1,753 (~438) | 1,800 (~450) | 0 | 0 |

The measured passage size is comfortably below the 8,192-token OpenAI/BGE limit and Cohere’s documented 128k limit. It roughly doubles the filing chunk count, but all 1,432 filing passages plus 25 news title/description chunks and 30 question texts total just 1,487 embedding inputs. Token counts are approximate and must be replaced with actual tokenizer/provider usage before any paid run.

The prototype retains flattened tables and can split them; a production splitter should prefer page and heading boundaries, keep each table together where feasible, and otherwise preserve table heading/row context on both sides of a split. Keep `doc_id`, page (nullable only for non-paginated sources), source URL, and source locator with every passage. Do not drop low-text/table passages without an explicit, auditable reason.

## 3. Embedding model options

Specifications below were checked against provider/model documentation on 2026-12-12. Package/model sizes are download sizes, not installed-environment totals.

| Candidate | Input limit / dimensions | Languages | Price or size | Speed and suitability |
|---|---|---|---|---|
| OpenAI `text-embedding-3-small` | 8,192 tokens; 1,536 dimensions by default | Multilingual; OpenAI reports improved multilingual benchmark performance over its prior embedding model | $0.02 / 1M input tokens | No local install; this was the provider selected for the capped pilot |
| Cohere `embed-v5.0-pro` | 128k tokens; selectable 256–2,048 dimensions (2,048 default) | 100+ languages, including French and English | Fetched official pricing page did not expose a numeric per-token price for this model; not costed | Hosted service; no API call or key selected |
| BAAI `bge-m3` | 8,192 tokens; 1,024 dimensions | 100+ languages | Model weights about 2.27 GB | Local speed not measured; no model downloaded or installed |

The OpenAI cost estimate for the actual planned sample is **426,236 estimated tokens**: 1,693,946 passage characters, 8,303 news title/description characters, and 2,693 question characters, divided by four. At the fetched OpenAI rate, the estimate is **$0.00853**, well under the $2 cap. This is an estimate, not actual tokenizer usage or spend.

The user selected OpenAI, but `OPENAI_API_KEY` was absent from the environment check. No API request was made, no embedding cache was created, and actual cost remains **$0**. Dense-only and hybrid semantic measurements are therefore pending. Before any future request, cache vectors by `(model, chunk_content_hash)`; `.gitignore` now excludes `data/cache/embeddings/`. Never log or read the key value.

## 4. Pilot evaluation

### Questions and method

The 30 draft questions cover exact terms, paraphrase, numeric lookup, cross-language retrieval, ticker filters, date cutoffs, news events, multi-chunk answers and no-answer cases. Four have an empty `gold_chunk_ids`: three date-cutoff questions and one question about intraday VWAP, which is not present in the text corpus. All gold IDs refer to stored page chunks or news items.

For a reproducible local baseline, BM25Okapi-style scoring was freshly run over all 9,641 filing chunks and 25 news title/description texts. Text was lowercased, Unicode accents normalized, and split into alphanumeric tokens; no stemming or stop-word list was used. The ticker and `published_at <= as_of_date` filters were applied before ranking, with up to 10 results per question. This is a lexical baseline, not a production search implementation.

The earlier one-off BM25 script was not saved, and its reported metrics could not be reproduced exactly. The tables here replace those one-off values with this explicitly described full-corpus run; do not combine the two runs.

### Results by question type

Metrics are averages across answerable questions only. For multi-chunk questions, recall is the fraction of gold IDs present in the top k. Dense and hybrid columns are pending because no embeddings were generated.

| Question type | Answerable n | BM25 hit@1 | BM25 recall@5 | BM25 recall@10 | BM25 MRR | Dense only | BM25 + dense RRF | RRF + reranker |
|---|---:|---:|---:|---:|---:|---|---|---|
| Cross-language | 4 | 0.000 | 0.000 | 0.000 | 0.000 | Not run | Not run | Not run |
| Exact term / named entity | 5 | 0.800 | 0.800 | 0.800 | 0.667 | Not run | Not run | Not run |
| Multi-chunk | 2 | 0.500 | 0.250 | 0.500 | 0.500 | Not run | Not run | Not run |
| News event | 3 | 1.000 | 1.000 | 1.000 | 1.000 | Not run | Not run | Not run |
| Numeric lookup | 8 | 0.875 | 0.750 | 0.875 | 0.450 | Not run | Not run | Not run |
| Paraphrase | 3 | 0.667 | 0.667 | 0.667 | 0.667 | Not run | Not run | Not run |
| Ticker-filtered | 1 | 0.000 | 0.000 | 0.000 | 0.000 | Not run | Not run | Not run |
| Date-bound, empty gold | 0 (3 empty-gold cases) | N/A | N/A | N/A | N/A | Not run | Not run | Not run |
| No-answer, empty gold | 0 (1 empty-gold case) | N/A | N/A | N/A | N/A | Not run | Not run | Not run |
| **All answerable** | **26** | **0.654** | **0.596** | **0.654** | **0.497** | **Not run** | **Not run** | **Not run** |

| Question language | Total questions | Answerable n | hit@1 | recall@5 | recall@10 | MRR |
|---|---:|---:|---:|---:|---:|---:|
| English | 16 | 12 | 0.833 | 0.708 | 0.833 | 0.494 |
| French | 14 | 14 | 0.500 | 0.500 | 0.500 | 0.500 |

The 3 date-bound questions and the single no-answer question are excluded from answerable relevance metrics. The BM25 run returned candidates for all four; these are possible false positives, not reviewed relevance judgements. Across the 300 returned top-10 rows, there were **0 ticker or as-of-date filter violations**. The poor cross-language result is a concrete reason to test multilingual dense retrieval once an approved credential is available.

For a future hybrid run, log each path’s rank before fusion and apply metadata filters first. Use Reciprocal Rank Fusion, for example `score(d) = Σ 1 / (k + rank_path(d))` with a documented `k` (initially 60), then report the same metrics by question type and language. Keep the four empty-gold cases to measure abstention/false-positive behavior.

### Reranking candidate

`BAAI/bge-reranker-v2-m3` is a multilingual local cross-encoder candidate. Its model weights are about 2.27 GB. It was not downloaded, and local latency has not been measured. A hosted reranker’s price was not established from the fetched official pages, so no hosted reranking estimate or call is proposed. If approved later, rerank only a small top-k candidate set after dense/BM25 retrieval and compare against RRF without reranking.

## 5. Vector-store options

| Option | Metadata filters | Idempotent update/delete | BM25 / hybrid | Footprint and persistence | Windows / Cloud Run |
|---|---|---|---|---|---|
| DuckDB + Parquet | SQL predicates before ranking | SQL updates/deletes or rewrite/upsert Parquet by stable key | BM25 can be implemented locally; dense brute-force scan needs no VSS extension | Already in the stack; Parquet files remain inspectable | Windows-friendly existing dependency; Cloud Run needs a durable volume or object-store strategy |
| LanceDB | Metadata prefiltering in query | `merge_insert` supports stable-key upserts; update and delete APIs documented | Built-in BM25 full-text search and hybrid search | Lance files; inspected Windows wheel for `lancedb==0.42.1` was 100,081,105 bytes (~95.4 MiB) | Windows wheel exists; embedded storage is easy locally, but production persistence still needs a durable location |
| Chroma | Metadata `where` filters and document filters | `upsert` updates existing IDs or inserts new ones; delete supported | Dense and sparse/hybrid options documented; full-text document filters are not a substitute for BM25 ranking | Persistent local client; inspected Windows wheel for `chromadb==1.5.9` was 23,542,454 bytes (~22.5 MiB), before transitive dependencies | Windows wheels exist; Docker deployment is documented, but durable storage must be configured for Cloud Run |

Wheel sizes are direct distribution sizes, not complete installed sizes. Chroma’s dependency tree is broader (including ONNX Runtime, gRPC, tokenizers and telemetry packages); no package was installed and total installed sizes were not measured. DuckDB VSS/HNSW is documented as experimental; persistent HNSW is unnecessary for this pilot.

A synthetic DuckDB brute-force scan over 9,641 random 1,536-dimensional vectors measured 12.634 ms median and 13.536 ms p95 over 15 warm queries, using four threads. This is search latency only, not retrieval quality, and the vectors were synthetic. At the current corpus size, keep DuckDB/Parquet and brute-force retrieval for the pilot. Consider LanceDB if real quality/latency measurements justify built-in BM25 + vector hybrid search; do not add a vector database dependency yet.

## 6. Proposed retrieval data model and rules

### Index/cache schema

Keep source passages and vectors separable so a model change does not require re-extracting documents.

| Table | Proposed fields and key |
|---|---|
| `retrieval_chunks` | `chunk_id` primary key; `doc_id`; `source_type`; `ticker`; `isin`; `doc_type`; `published_at`; `reporting_period`; `language`; `page_number` (nullable only for non-paginated sources); `source_url`; `source_locator`; `attachment_hash`; `chunk_content_hash`; `chunker_version`; `text` |
| `chunk_sources` | One row per citation/filter alias: `chunk_id`, source record ID, ticker, ISIN, publication date, URL, page/locator. Key by `(chunk_id, source_record_id, source_locator)` |
| `chunk_embeddings` | `model_id`, `chunk_content_hash`, dimensions, vector, created timestamp. Cache key `(model_id, chunk_content_hash)` |

Use a stable chunk ID derived from source record, page/locator, passage offsets and chunker version. The embedding cache key is separately `(model_id, chunk_content_hash)`. For exact duplicate attachments, share the indexed text/vector only when attachment, page and normalized passage match, while retaining every source alias. This avoids duplicate ranking weight without losing citations or ticker/date filtering.

### Retrieval and validation rules

1. Apply ticker, document-type and publication-date filters **before** lexical/vector ranking. For `as_of_date`, include only records published on or before that date; normalize timestamps to UTC and define date-only cutoffs as inclusive through the end of that Europe/Paris calendar date.
2. Cite filing results with document ID, page, source URL and locator. News has no meaningful page number; keep `page_number=null`, and cite its stable news ID, title and URL rather than inventing a page.
3. Keep source records and citation aliases even when identical attachment/page text is indexed once. Do not collapse distinct documents solely because body text happens to match.
4. Persist the chunker version and content hash. Upserts must be stable-keyed and idempotent; stale/deleted source aliases must not remain eligible for filtering or citations.
5. Retain low-text and table passages in the corpus with quality flags initially. Any index exclusion needs an explicit rule and a reported count. Unit tests should cover empty text, table preservation, chunk boundaries, duplicate aliases, and filters.
6. Log lexical and dense ranks separately before RRF. Test `hit@1`, `recall@5`, `recall@10`, MRR, no-answer behavior, and ticker/date-filter violation rate, segmented by type and language.

## 7. Open decisions and implementation plan

### Open decisions for review

- Confirm whether to proceed with OpenAI embeddings after `OPENAI_API_KEY` is configured in the environment. The key must not be pasted into chat or stored in source files.
- Decide whether to test local BGE-M3; its weights alone are about 2.27 GB and speed remains unknown until installation, which requires approval.
- Approve or adjust the ~400-token passage target and ~50-token overlap after reviewing table/heading behavior.
- Review the 30 `reviewed:false` questions and gold IDs before treating evaluation changes as meaningful.
- Decide whether to include untagged news in ticker-filtered results (22/25 news rows have no ticker tags).
- Keep DuckDB/Parquet for the first retrieval implementation unless a measured requirement justifies LanceDB or Chroma.

### Small implementation steps and test strategy

1. Define canonical source aliases, chunk IDs, language metadata and duplicate attachment handling; add small fixture tests for idempotent ingestion and citation preservation.
2. Add a versioned passage chunker that retains pages, headings and tables; test known fixtures for overlap, source locators, empty pages and table splits.
3. Add an `EmbeddingProvider` interface and local ignored cache keyed by model/content hash. Unit tests mock provider calls and verify cache reuse; tests never call a paid service.
4. Implement DuckDB/Parquet prefiltered BM25 and dense brute-force retrieval; test metadata filters, score ordering, citations and no-answer cases.
5. Add RRF with per-path rank logging and evaluate on the reviewed pilot set. Record any tokenizer/provider-reported token counts and spend before expanding the sample.
6. After baseline quality review, grow the evaluation set toward the roadmap target of about 200 questions. Only then benchmark an approved reranker or vector store against the current simple baseline.

## Sources checked

- OpenAI embeddings: <https://platform.openai.com/docs/guides/embeddings>
- OpenAI pricing: <https://openai.com/api/pricing/>
- Cohere Embed documentation: <https://docs.cohere.com/v2/docs/embeddings>
- Cohere pricing: <https://cohere.com/pricing>
- BAAI BGE-M3 model card: <https://huggingface.co/BAAI/bge-m3>
- BAAI multilingual reranker model card: <https://huggingface.co/BAAI/bge-reranker-v2-m3>
- DuckDB VSS extension: <https://duckdb.org/docs/stable/core_extensions/vss>
- LanceDB ingestion/upsert: <https://docs.lancedb.com/enterprise/v1-16-1/ingestion>
- LanceDB full-text and hybrid search: <https://docs.lancedb.com/enterprise/v1-16-1/search/full-text-search>
- Chroma update/upsert: <https://docs.trychroma.com/docs/collections/update-data>
- Chroma clients/persistence: <https://docs.trychroma.com/docs/run-chroma/clients>
- LanceDB package release sizes: <https://pypi.org/project/lancedb/0.42.1/>
- Chroma package release sizes: <https://pypi.org/project/chromadb/1.5.9/>
