# fin-agent

Financial assistant agent tracking the CAC 40: ingests prices/volumes, news and company filings, and produces cited daily briefs.

> Work in progress. See `docs/decisions.md` for design choices and `docs/ROADMAP.md` for the plan.

## Quickstart
```bash
uv sync
uv run finagent ingest-prices --start 2024-01-01
uv run finagent ingest-factors --start 2024-01-01
uv run finagent ingest-news --since 2024-01-01
uv run finagent ingest-news --provider all --since 2024-01-01
uv run finagent validate
uv run finagent detect-moves --date 2026-12-11 --z 2.0
uv run finagent explain-candidates --date 2026-12-11 --ticker AIR.PA
uv run pytest
```

## News ingestion
`finagent ingest-news --since YYYY-MM-DD` reads enabled feeds from
`config/feeds.yaml`. A feed is ingested only when both `enabled` and
`terms_checked` are true; review each site's terms yourself, then update that
feed's `terms_checked` value. The provider checks robots rules, uses a
descriptive User-Agent,
conditional GET, timeouts, retries and per-host pacing, and never fetches
linked articles. Poll intervals, HTTP validators, last-success time, and entry
counts are stored locally in the git-ignored `data/state/rss-state.sqlite3`.
On a feed's first successful fetch, `--since` is ignored so its current feed
window can be backfilled; entries without a usable published/updated date use
their fetch time and are marked `date_estimated`.

Select a subset with
`finagent ingest-news --provider rss --feeds easybourse_articles,amf_news --since YYYY-MM-DD`.
`finagent feeds-check` checks health, response time, freshness, entry fields,
and robots availability for configured feeds. Use `--feeds name,...`,
`--stale-days 7`, or `--json` to narrow or format the report. Disabled feeds
are reported without requesting their feed URL; robots-disallowed feeds are
reported but not fetched. `google_news_company` is disabled because its host currently
disallows the feed path in `robots.txt`; if enabled after that changes and terms
are reviewed, requests are capped at five companies per run by default.
`EntityTagger` assigns CAC 40 tickers by matching configured company names and
aliases in titles and summaries; optional semicolon-separated regular
expressions in `exclude_patterns` suppress ambiguous alias matches. Every valid
article is retained even without a ticker match. Ticker, sector, and bilingual
theme tags are enrichment metadata, stored as Parquet list columns. Bilingual
theme keywords and optional exclusions are configured in `config/themes.yaml`.
The hand-curated approximate exposure map lives in `data/universe/exposures.csv`.

Use `--provider rss`, `--provider marketaux`, or `--provider all` to choose
sources. `all` continues with RSS and warns if `MARKETAUX_API_KEY` is missing.
Marketaux is optional: set the key in your environment. News ingestion queries
its global finance-news endpoint without symbol filters, so stories without a
CAC 40 entity can be retained; company matching remains local enrichment.
`finagent resolve-symbols` is still available for conservative `.PA` entity
mapping, accepting only equity candidates with a French country value, a
matching company name, and a local ticker/ISIN association. Uncertain
candidates are recorded in `data/universe/symbol_review.csv`. Marketaux
requests are capped locally at 100 per UTC day and quota/rate-limit responses
stop gracefully.

News metadata is idempotently stored in `data/parquet/news.parquet`. Duplicate
normalized URLs are merged; normalized title hashes are deduplicated across
sources within 48 hours, retaining the earliest item and recording other feed
names in `duplicate_sources`. Marketaux raw JSON responses are saved in
`data/raw/news/`; RSS XML and linked article bodies are not stored. RSS records
retain source feed, original publisher when supplied, language, and regulatory
item type for AMF feeds. `finagent validate` checks canonical URLs, titles, and
publication times, and reports seven-day coverage by ticker and feed, including
untagged and duplicate-source counts.

## Factors and news candidates
The user-confirmed symbols in `data/universe/factors.csv` are ingested separately
from stock prices into `data/parquet/factor_prices.parquet`. The current factor
universe includes the CAC 40 index, Brent, EUR/USD, and VIX; no 10-year yield
symbol was confirmed, so none is configured. Factor identifiers and provider
symbols must be reviewed before adding new rows.

`finagent detect-moves --date YYYY-MM-DD --z 2.0` reports close-to-close stock
and factor changes with z-scores against the preceding 60 available daily
changes. A score is unavailable until 60 prior changes exist; missing sessions
are not forward-filled. `finagent explain-candidates --date YYYY-MM-DD
--ticker AIR.PA` ranks articles from the prior observed close to the selected
session close (17:30 Europe/Paris), by direct ticker, sector, then configured
theme exposure. These are candidate associations only, not evidence that news
caused a price move.

## CAC 40 universe
The CAC 40 constituent names and ISINs in `data/universe/cac40.csv` are based on
Euronext's [CAC 40 index composition](https://live.euronext.com/en/product/indices/FR0003500008-XPAR),
as displayed on 2026-12-11. The CSV contains exactly 40 unique stocks and the
columns `ticker`, `name`, `isin`, `sector`, and `aliases`, with optional
`marketaux_symbol` and `exclude_patterns` columns. `ticker` uses Yahoo Finance
symbols for price ingestion; separate aliases with `|` and exclusion regexes
with `;`.

## Structured financial facts (phase 3b-1)
`finagent extract-facts --ticker MC.PA` extracts numeric Inline XBRL facts from
the issuer's filing packages already present under `data/raw/filings/`. It uses
the pinned Arelle 2.48.1 parser in offline mode; taxonomy resources are cached
under the git-ignored `data/raw/taxonomies/arelle/` directory. Missing taxonomy
resources stop extraction with an error instead of triggering a network request.
Raw facts, including unmapped concepts and dimensions, are stored in
`data/parquet/xbrl_facts_raw.parquet`; exact QName matches from
`config/metrics.yaml` are stored separately in
`data/parquet/financial_facts.parquet`.

Use `finagent facts-show --ticker MC.PA --metric revenue` to inspect the latest
mapped period by default, or pass `--period 2025` to select an earlier year.
Output includes unit, period, mapping-review status, registry notes, and source
locator. Dimensional facts are retained but excluded from queries by default;
pass `--include-dimensions` to show them. Issuer-specific or adjusted mappings
remain separate from generic IFRS metrics and are flagged for review. A sample
of parsed 2025 annual-report facts is in
[`docs/facts_review_sample.md`](docs/facts_review_sample.md); values there are
not manually verified.

This phase covers deterministic numeric facts in local XBRL packages only. It
does not extract figures from PDF press releases, handle half-year or quarterly
press-release figures, or extract qualitative guidance; those remain out of
scope for this implementation.

## Retrieval baseline (phase 4-1)
`finagent index-chunks` builds retrieval passages, source aliases and citation
metadata from filing chunks, news, staged earnings PDFs and five local ESEF
annual reports. It keeps low-text and boilerplate-candidate passages, deduplicates
exact attachment text for indexing, and retains every filing alias.

Use `finagent embed-chunks --model text-embedding-3-small --estimate-only`
to estimate a paid embedding run, then add `--confirm-estimate` to execute it.
The cached vectors are stored under the git-ignored `data/cache/embeddings/`
directory. Search with:

```bash
uv run finagent search --query "Hermes H1 2026 revenue" --ticker RMS.PA --mode hybrid
uv run finagent search --query "chiffre d'affaires LVMH" --ticker MC.PA --mode bm25 --as-of 2026-07-28
uv run finagent search --query "first-half sales" --ticker RMS.PA --mode dense --include-untagged
```

The default hybrid mode uses reciprocal-rank fusion with k=60 after ticker,
document-type and Europe/Paris as-of filters. Search results cite filing/page
or source URL and date when available. No abstention threshold is implemented
yet; the manual failure review is in
[`docs/eval_failure_review.md`](docs/eval_failure_review.md).

Phase 4-2 adds the 38 deferred filing packages incrementally. Re-run
`finagent index-chunks`; existing base chunks are reused, 37 ESEF XHTML packages
are indexed by report/part locator, and the remaining non-ESEF ZIP is listed
but not processed. The report is written to
[`docs/deferred_filings_index_report.md`](docs/deferred_filings_index_report.md).
No embeddings are generated during this step.

## Run the search demo

Windows PowerShell: start the backend first, then the frontend in a second
terminal.

Backend:

```powershell
uv run finagent serve
```

Frontend:

```powershell
$env:Path = "C:\Program Files\nodejs;" + $env:Path
Set-Location web
npm install
npm run dev
```

Open `http://localhost:5173` (not `127.0.0.1:5173`); the backend only permits
requests from this frontend origin. The backend listens only on
`127.0.0.1:8000`. Dense and hybrid search use the existing cached pilot vectors;
without enough coverage or `OPENAI_API_KEY`, the API falls back to BM25.
Local PDF sources open through the backend; local ESEF archives download instead
and need to be opened separately. External source links depend on their publisher.

Select **Evaluation**, choose a question and build a pool. The default pool
combines up to 10 results each from BM25, dense small and hybrid small with
legacy proposals. It uses cached query and corpus vectors only, without paid
calls. Missing vectors and coverage are shown in the pool controls. Review
each passage blind using **Yes**, **Partial**, **No** or **Wrong scope**,
and open the full source to check it. Search more can add a manual passage.
Undo appends an unjudged record; it never deletes a prior judgment.

Frozen pool snapshots and judgments are appended to
`data/eval/pools.jsonl` and `data/eval/relevance_judgments.jsonl`. Question
flags and user questions remain in `data/eval/review_verdicts.jsonl` and
`data/eval/user_questions.jsonl`; `pilot_questions.jsonl` is never edited.
These journals are tracked, so inspect them before committing.

Pooled metrics are provisional and use the latest frozen pool for each
question. Unjudged passages are reported separately and treated as
nonrelevant only in the displayed lower-bound numerator. Recall is relative
to judged relevant passages in the pool, not a bound on true corpus recall;
pool selection can bias results. Recall and nDCG exclude questions without
known relevant passages and show their own sample count. Repeated content
within a ranking counts once at its best original rank; precision uses the
requested cutoff as its denominator. Cutoffs beyond the saved pool depth are
not calculated; MRR is limited to that depth. The old gold-based
metrics remain separately labeled legacy. The as-of date includes the whole
Europe/Paris calendar day.
If the question list reports that the evaluation API is missing, stop the old
backend with Ctrl+C and restart `uv run finagent serve` from the project root.

## Status
- [ ] Phase 1: universe + prices/volumes + data quality
- [x] Phase 2: Marketaux + RSS news connectors and entity tagging
- [ ] Phase 3: filings connector
- [ ] Phase 4: RAG + evaluation set
- [ ] Phase 5: agent with tools
- [ ] Phase 6: API, Docker, Cloud Run, CI/CD
