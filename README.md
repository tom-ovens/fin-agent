# fin-agent

Financial assistant agent tracking the CAC 40: ingests prices/volumes, news and company filings, and produces cited daily briefs.

> Work in progress. See `docs/decisions.md` for design choices and `docs/ROADMAP.md` for the plan.

## Quickstart
```bash
uv sync
uv run finagent ingest-prices --start 2024-01-01
uv run finagent resolve-symbols
uv run finagent ingest-news --since 2024-01-01
uv run finagent ingest-news --provider all --since 2024-01-01
uv run finagent validate
uv run pytest
```

## News ingestion
`finagent ingest-news --since YYYY-MM-DD` uses the Les Echos RSS feed configured
in `config/feeds.yaml` by default. It checks the feed host's `robots.txt`, sends
a descriptive User-Agent, reads only RSS metadata, and does not fetch linked
articles. `EntityTagger` assigns CAC 40 tickers by matching configured company
names and aliases in titles and summaries; optional semicolon-separated regular
expressions in `exclude_patterns` suppress ambiguous alias matches.
The Les Echos site terms require prior written authorization for automated
extraction; obtain applicable permission before using this feed in another
environment.

Use `--provider rss`, `--provider marketaux`, or `--provider all` to choose
sources. `all` continues with RSS and warns if `MARKETAUX_API_KEY` is missing.
Marketaux is optional: set the key in your environment and run
`finagent resolve-symbols` to resolve conservative `.PA` mappings. Only
equity candidates with a French country value, a matching company name, and a
local ticker/ISIN association are accepted; uncertain candidates are recorded
in `data/universe/symbol_review.csv`. The API response does not currently
provide an ISIN, so candidates that cannot be matched to the local universe
listing remain unresolved for manual review. Marketaux requests are capped
locally at 100 per UTC day and quota/rate-limit responses stop gracefully.

News metadata is idempotently stored in `data/parquet/news.parquet`, deduped by
normalized URL and normalized title. Marketaux raw JSON responses are saved in
`data/raw/news/`; RSS XML and linked article bodies are not stored.
`finagent validate` checks news for duplicate normalized URLs or titles, empty
titles, and future publication timestamps.

## CAC 40 universe
The CAC 40 constituent names and ISINs in `data/universe/cac40.csv` are based on
Euronext's [CAC 40 index composition](https://live.euronext.com/en/product/indices/FR0003500008-XPAR),
as displayed on 2026-12-11. The CSV contains exactly 40 unique stocks and the
columns `ticker`, `name`, `isin`, `sector`, and `aliases`, with optional
`marketaux_symbol` and `exclude_patterns` columns. `ticker` uses Yahoo Finance
symbols for price ingestion; separate multiple aliases and exclusion regexes
with `|`.

## Status
- [ ] Phase 1: universe + prices/volumes + data quality
- [x] Phase 2: Marketaux + RSS news connectors and entity tagging
- [ ] Phase 3: filings connector
- [ ] Phase 4: RAG + evaluation set
- [ ] Phase 5: agent with tools
- [ ] Phase 6: API, Docker, Cloud Run, CI/CD
