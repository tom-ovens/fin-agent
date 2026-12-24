# fin-agent in two minutes

A research assistant for the 40 CAC 40 stocks. It answers company questions and
writes a daily market brief, and every statement cites a stored source. It
summarizes and analyzes; it never gives buy/sell recommendations.

## Architecture

```mermaid
flowchart LR
    subgraph Ingestion
        Y[Yahoo Finance<br/>prices, factors] --> P[(Parquet)]
        R[RSS + Marketaux<br/>news metadata] --> P
        A[AMF info-financiere<br/>PDF releases, ESEF] --> RAW[(data/raw)]
        RAW --> X[PDF pages, tables<br/>XBRL facts]
        X --> P
    end
    subgraph Retrieval
        P --> C[Chunks + citation<br/>metadata]
        C --> B[BM25]
        C --> D[Dense embeddings]
        B --> F[RRF fusion<br/>ticker, period, as-of filters]
        D --> F
    end
    subgraph Serving
        F --> E[Evidence]
        P --> M[Moves, z-scores]
        M --> E
        E --> G[LLM: JSON statements<br/>with evidence IDs]
        G --> API[FastAPI] --> UI[React UI]
    end
```

- **Every source sits behind a Protocol**, so providers can be swapped. Ingestion
  is idempotent, raw files are never modified, and each news item and filing
  keeps its provenance (source, URL, fetched_at, published_at).
- **News is metadata only** (title and summary); linked articles are never
  fetched. Feeds are used only after their terms and `robots.txt` are checked.
- **Retrieval** is BM25, dense or hybrid (reciprocal-rank fusion, k=60), with
  ticker, reporting-period and Europe/Paris as-of filters. Without vectors or an
  API key it falls back to BM25 and says so.
- **Generation** uses strict JSON output. Each statement must cite known evidence
  IDs, and the model can abstain when evidence is insufficient. The system prompt
  treats the question and evidence as untrusted data and forbids causal claims
  that the sources do not make.
- **Costs are explicit**: embeddings are estimated before any paid run, and
  generation needs a confirmed request in the UI.

## Evaluation

- `gold-v1`: 29 reviewed questions (25 answerable, 4 that must be refused or are
  date-bound), English and French, with a fixed dev/test split.
- Retrieval metrics: Hit@1, Recall@5/10, MRR, nDCG@10 and filter violations
  (`uv run finagent evaluate-gold`).
- Review tooling in the UI: blind pooled passage judgments and append-only
  journals, so no judgment is ever overwritten.

### Current results

From [`eval_results_gold_v1_1.md`](eval_results_gold_v1_1.md) (25 answerable
questions, current chunker, Gold migrated to `gold-v1.1`):

| Variant | Hit@1 | Recall@10 | MRR |
|---|---:|---:|---:|
| BM25 | 0.40 | 0.26 | 0.47 |
| Multi-query BM25 + period rerank | 0.44 | 0.28 | 0.50 |

- Fixing how Gold IDs are matched to ranked IDs tripled Hit@1 on the same corpus
  (0.12 to 0.36): earlier numbers mostly measured a label-format mismatch.
- The current chunker (structured tables, period routing) is on par with the old
  one; differences are within one question.
- Dense and hybrid results on a fully embedded corpus, and answer-level metrics
  (`finagent evaluate-answers`), are pending a paid run.

## Known limits

- The evaluation set is small (6 test questions): it shows trends, not a
  winner.
- Answer quality is measured by `finagent evaluate-answers` (abstention, Gold
  citation, number grounding, optional LLM judge), but no run is published yet.
- The `gold-v1.1` mapping is automatic and still needs a human review.
- The assistant is a fixed retrieve-then-generate pipeline, not a tool-using
  agent.
- The corpus lives in the git-ignored `data/`, so CI cannot run the retrieval
  evaluation; that needs a small versioned fixture corpus.
- Not built yet: Docker, Cloud Run deployment, observability.

## Where to look

| Topic | File |
|---|---|
| Design decisions | [`decisions.md`](decisions.md) |
| Plan | [`ROADMAP.md`](ROADMAP.md) |
| Retrieval failures, by hand | [`eval_failure_review.md`](eval_failure_review.md) |
| Evaluation UI | [`eval_ui_requirements.md`](eval_ui_requirements.md) |
| Filing sources | [`filings_ir_sources.md`](filings_ir_sources.md) |
