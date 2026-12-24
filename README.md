# fin-agent

Financial assistant agent tracking the CAC 40: ingests prices/volumes, news and company filings, and produces cited daily briefs.

> Work in progress. Start with [`docs/overview.md`](docs/overview.md) (architecture,
> results and limits in two minutes). See `docs/decisions.md` for design choices and
> `docs/ROADMAP.md` for the plan.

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
uv run pytest                 # unit tests; local_data tests are deselected
uv run pytest -m local_data   # corpus checks against your local data/ index
```

CI (`.github/workflows/ci.yml`) runs `ruff check`, `ruff format --check`,
`pytest` and the frontend type-check and build on every push and pull request.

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
News evidence shown in the Assistant is labeled as metadata-only: it contains
the title and RSS or provider summary, but not the full linked article. Source
feed and publisher information are displayed where available, and generated
answers are instructed not to extend claims beyond the supplied metadata.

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

## Inspect PDF tables locally

For an experimental, page-by-page comparison of PDF text and detected table
cells, run:

```powershell
uv run finagent inspect-pdf-page "data\raw\filings\lvmh_earnings_h1_2025.pdf" --page 2
```

The JSON output includes the physical page number, original extracted text,
table bounds, possible headers and cell rows. Table detection can miss tables
or misalign values; always verify against the PDF. Low-text pages are flagged
but not OCR'd. This command processes one page locally, without embeddings or
paid calls, and does not change raw files, the index, or evaluation judgments.
It is a diagnostic only; existing ingestion continues to use plain page text.

## Retrieval baseline (phase 4-1)
`finagent index-chunks` builds retrieval passages, source aliases and citation
metadata from filing chunks, news, staged earnings PDFs and five local ESEF
annual reports. It keeps low-text and boilerplate-candidate passages, deduplicates
exact attachment text for indexing, and retains every filing alias.
On an existing index it adds filings and news that have no source alias yet;
`finagent index-chunks --rebuild` rebuilds the index from scratch, for example
after a chunker change.

Company questions use deterministic multi-query retrieval. The original
question is expanded with recognized financial terms and paired with
ticker/company/reporting-period variants. BM25 rankings are fused with
reciprocal-rank fusion, and cached or newly generated small-model dense rankings
are included when an API key and ticker vectors are available. If dense retrieval
is unavailable, the Assistant explicitly reports BM25 fallback rather than
silently treating the search as complete.

Use `finagent embed-chunks --model text-embedding-3-small --estimate-only`
to estimate a paid embedding run, then add `--confirm-estimate` to execute it.
The cached vectors are stored under the git-ignored `data/cache/embeddings/`
directory. Search with:

```bash
uv run finagent search --query "Hermes H1 2026 revenue" --ticker RMS.PA --mode hybrid
uv run finagent search --query "chiffre d'affaires LVMH" --ticker MC.PA --mode bm25 --as-of 2026-07-28
uv run finagent search --query "first-half sales" --ticker RMS.PA --mode dense --include-untagged
```

Run the cached-only Gold evaluation with:

```bash
uv run finagent evaluate-gold --include-dense
```

It reports Hit@1, Recall@5, Recall@10, MRR, nDCG@10 and filter violations for
BM25 and deterministic multi-query BM25. Cached dense variants are added only
when their vectors are present. By default it uses the frozen reviewed set
`gold-v1` (`data/eval/frozen_gold_v1.jsonl`: 29 questions, 25 answerable, fixed
dev/test split; see [`docs/frozen_eval_baseline.md`](docs/frozen_eval_baseline.md)).
The original 30 drafts in `pilot_questions.jsonl` stay `reviewed: false` and are
never edited. With 6 test questions, this set cannot establish a model winner.
Pass `--gold-file data/eval/frozen_gold_v1_1.jsonl` to evaluate the set migrated
to the current chunker (`finagent migrate-gold`); current results are in
[`docs/eval_results_gold_v1_1.md`](docs/eval_results_gold_v1_1.md).
`finagent evaluate-answers [--judge]` prints an offline estimate for answer-level
checks and runs the paid model calls only with `--confirm-paid`.

The default hybrid mode uses reciprocal-rank fusion with k=60 after ticker,
document-type and Europe/Paris as-of filters. Search results cite filing/page
or source URL and date when available. No abstention threshold is implemented
yet; the manual failure review is in
[`docs/eval_failure_review.md`](docs/eval_failure_review.md).

Filing page chunks now retain section and table context. Detected PDF tables
are indexed as structured row passages with company, reporting period, page
and table metadata. English/French questions can also route explicitly by
quarter, half-year or annual reporting period and expand recognized financial
metric terms before BM25 ranking. Table detection and metadata heuristics may
remain incomplete; source pages stay available for verification.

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

Select **Evaluation** and open **15-minute review** to judge a fixed selection
of up to 60 previously unjudged passages across question types. The estimate
assumes 15 seconds per passage; checking sources can take longer. If no short
queue exists, select **Prepare short review**. Skip is temporary; undo appends
an unjudged record. Notes are saved with a judgment, not when skipping.
The short sample is biased and cannot establish a model winner; all other
passages remain unjudged. The full **Judge passages** view is still available.

In the full view, choose a question and build a pool. The default pool
combines up to 10 results each from BM25, dense small and hybrid small with
legacy proposals. It uses cached query and corpus vectors only, without paid
calls. Missing vectors and coverage are shown in the pool controls. Review
each passage blind using **Yes**, **Partial**, **No** or **Wrong scope**,
and open the full source to check it. Search more can add a manual passage.
Undo appends an unjudged record; it never deletes a prior judgment.

Frozen pool snapshots and judgments are appended to
`data/eval/pools.jsonl` and `data/eval/relevance_judgments.jsonl`.
The fixed short queue is stored separately in `data/eval/quick_review.jsonl`.
It uses the pools already present and makes no search or embedding calls.
Question flags and user questions remain in `data/eval/review_verdicts.jsonl` and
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

## Assistant and daily brief (Phase 5 MVP)

Start the backend and frontend as described above, then open **Assistant**.
Choose a company and question, or select **Daily brief** and a trading date.
Questions use local data and can optionally call a model. Daily briefs require
an explicitly confirmed OpenAI request. Briefs refresh missing Yahoo prices
and check approved RSS feeds and AMF filings for the five largest moves and
every company with an absolute z-score above 2. A missing or unfinished date
falls back to the latest comparable day on or before it; both dates and any source
failures are shown. CAC 40 stock prices are displayed in EUR; the price
Parquet schema does not record currency or perform currency conversion.

For company questions, the assistant refreshes official AMF filings for the
selected verified issuer from 2023 through the selected **As of** date on every
question. Metadata and extracted filings are reused; up to 100 pending PDFs may
be downloaded and indexed in one refresh, with unsupported or oversized PDFs
deferred. Newly released filings are therefore discovered repeatedly rather than
only when no existing filing evidence is found. Retrieval filters to an
explicit quarter, half-year or annual period when recognized, for example
Q1 2026 or the 2025 results. Publication dates cannot exceed the selected
**As of** date. Source failures and missing coverage appear in the data and
coverage notes. Automatic period matching is limited to recognized
quarter-and-year expressions and may miss releases with ambiguous titles.
Choose **Show evidence only** or explicitly **Generate with OpenAI**. Generating
confirms the displayed privacy notice and may incur charges. Company questions
also show a hoverable one-year chart of daily closing prices, with the latest
daily move and 60-return z-score. Missing stock prices are fetched from Yahoo
without overwriting stored rows; unavailable or incomplete history is reported.

The market overview refreshes the configured CAC 40 index, VIX, EUR/USD and
Brent indicators through Yahoo Finance. It shows a rolling 12-month chart of
daily CAC 40 closes ending on the report date, plus the latest available
indicator closes and changes. The CAC 40 z-score uses the preceding 60
observed returns, excluding the current return. Missing history, stale
indicator dates and refresh failures are reported. Indicator closes can have
different market closing times; Brent is the configured continuous future in
USD per barrel, and EUR/USD is USD per euro. On the current Paris day, VIX,
EUR/USD and Brent use earlier observations because their sessions may still be
open. Indicator evidence is also sent
to the AI with citations.

The brief includes all available report-day news matched to CAC 40 companies
or market-wide topics, plus news from the preceding six Paris calendar days
for the five largest moves and every company with |z| > 2. Articles mentioning
multiple companies are sent only once. Relevance is based on company tags,
aliases and market-topic keywords; it can miss or misclassify articles. The
model is instructed not to discuss non-CAC 40 companies, but its output is
not guaranteed. Company coverage also includes up to one indexed filing per
focused company from the same seven-day window. RSS feeds may not retain
historical items and cannot guarantee news for a past date; an empty report-day
news section states this explicitly. Only configured, approved feeds are used.
AMF checks only verified issuers and downloads at most five
new attachments; non-PDF files and PDFs over 20 MiB or 150 pages are deferred.
New passages are added to lexical search without generating embeddings or
changing evaluation judgments. Coverage may be partial.
News ingestion coverage is tracked independently for each Europe/Paris
calendar day in `data/state/news-coverage.sqlite3`. Live brief refreshes record
`partial` after at least one enabled feed succeeds and `none` when no enabled
feed succeeds. Use `finagent news-coverage --date YYYY-MM-DD` to inspect a day,
and `finagent news-coverage --date YYYY-MM-DD --status full` only after
confirming that the available approved sources were ingested completely for
that end-of-day window. `finagent ingest-news --coverage-status partial|full|none`
and `--coverage-date YYYY-MM-DD` can record the result of a manual ingestion
run. A full record is not downgraded by later partial refreshes.
The brief displays company names, separate sorted charts of all available
losers and winners, cited company coverage and relevant report-day headlines
and source summaries from the available feeds. News is not ranked by
importance. News mentioning a company does not establish why its price moved.
The frontend language selector sends the selected English or French language
to OpenAI for generated company answers and daily briefs. French mode requests
natural French output while preserving ticker symbols and numeric values.
Z-scores compare the day's return with the mean and sample standard deviation
of the preceding 60 observed returns, excluding the current return. Missing
history or zero historical volatility makes the score unavailable; the brief
tries to fetch up to 160 calendar days of prices and reports missing coverage.
The AI analysis has two sections: market moves and related coverage, followed
by brief summaries of the available matching report-day news. The moves section
uses the selected news, filings and all available stock moves. Report-day news
is summarized in batches of up to eight articles; the API checks that every
article ID is cited and retries only omitted articles once per batch. If a
retry still misses articles, the brief flags them and links to their sources.
Citation coverage does not verify that a summary accurately represents its source.
The selected date filters publication dates, not financial reporting periods.

To generate a daily brief, set `OPENAI_API_KEY` in the backend environment,
confirm the consent checkbox and select **Generate with OpenAI**. Example in
PowerShell:

```powershell
$env:OPENAI_API_KEY = "your-key"
uv run finagent serve
```

Never put the real key in source files or the frontend. The default model is
`gpt-6-luna` with reasoning disabled; `FINAGENT_OPENAI_MODEL` may select another compatible Chat
Completions model. Each deliberate generation sends the question and selected
evidence excerpts to OpenAI and may incur charges. Do not send sensitive
information. No model is called when no evidence exists. Excerpts are limited
to 1,200 characters and output to 1,600 tokens; the number of matching news
items is not capped, so large briefs can cost more or exceed the model's
context limit. Daily briefs make one call for the market summary and one
additional call per news batch, plus at most one retry per incomplete batch,
so their cost increases with news volume.
Displayed token usage is the total across all calls.
Expand **Evidence and sources** to inspect all supplied evidence and its
available source links. Expand **Data and coverage notes** at the end of the
result for warnings and links to any unsummarized articles. After a successful
generation, **OpenAI request and
response** shows the exact request and response bodies for each call; headers and the API key
are excluded. These bodies contain the question, evidence, and generated text
and are returned to the browser, so only use the API in a trusted environment.
They are not persisted by this feature and are unavailable after a failed
generation or when no model call was made.
These limits are **not a monetary spending cap**. One explicit rate-limit
response may be retried; network failures are not automatically retried.
If generation fails, the API reports whether the response hit the output limit,
was refused, had an invalid answer schema, or lacked valid usage metadata,
without exposing the provider's response text.
Generation requests strict JSON-schema output; the configured OpenAI model must
support structured outputs and the schema's string and array constraints.

Generated statements must reference known evidence IDs; an invalid response
is rejected. This validates citation identifiers, not factual support: check
the linked source and reporting period yourself. The model can abstain when
evidence is insufficient. Neither matching news nor a filing proves why a
price moved. This first version uses deterministic local tool orchestration,
not an autonomous multi-step agent, and provides no investment recommendations.

## Status
- [x] Phase 1: universe + prices/volumes + data quality
- [x] Phase 2: Marketaux + RSS news connectors and entity tagging
- [x] Phase 3: AMF filings connector, PDF extraction, XBRL facts
- [x] Phase 4: retrieval (BM25, dense, hybrid) + seed evaluation set (`gold-v1`, 29 questions)
- [~] Phase 5: assistant and daily brief MVP (deterministic retrieval + cited generation, no tool-using agent yet)
- [~] Phase 6: CI (lint, format, tests, web build) done; Docker, Cloud Run, eval gate and observability not started
