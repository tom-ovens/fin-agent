# Decision log

## 001 - Provider interface for market data
- Context: free data sources are unofficial or limited and may change.
- Decision: access prices through a `MarketDataProvider` Protocol.
- Alternatives: call yfinance directly everywhere.
- Trade-offs: slightly more code, but providers can be swapped and mocked in tests.

## 002 - Parquet + DuckDB storage
- Context: small, analytical, columnar data; no server wanted.
- Decision: store OHLCV in Parquet, query with DuckDB.
- Alternatives: SQLite, Postgres.
- Trade-offs: simple and fast locally; revisit when deploying.

## 003 - Package build backend and universe input
- Context: Phase 1 needs an installable `src/` package with a `finagent` CLI, and
  the workspace universe file currently contains only three rows.
- Decision: use Hatchling as the build-only backend and require exactly 40 unique
  ticker rows from the user-provided official Euronext CSV before loading it.
- Alternatives: no build backend, or accepting a partial universe.
- Trade-offs: Hatchling adds one build-time dependency; strict universe validation
  prevents ingestion from appearing complete while the official list is missing.

## 004 - Marketaux news metadata connector
- Context: Phase 2 needs broad financial news coverage for CAC 40 companies,
  provider-specific symbol lookup, and a path to add RSS sources later.
- Decision: use Marketaux as the initial API connector and reserve RSS as a
  complementary future source; persist normalized article metadata and raw API
  response JSON, but not article body text. Resolve Marketaux symbols through
  exact company-name/alias matches rather than converting Yahoo tickers.
- Alternatives: use Finnhub company-news as the only provider, scrape full
  article text, or implement RSS in the same phase.
- Trade-offs: Marketaux's API key, quotas, and symbol resolution are required.
  Finnhub's company-news endpoint is limited to North American companies and
  therefore cannot cover the CAC 40 by itself. Metadata-only storage supports
  provenance and citation while reducing copyright and storage concerns. RSS
  remains out of scope until a separate connector is requested.

## 005 - Conservative French Marketaux symbol matching
- Context: Marketaux entity search can return multiple listings and instruments
  for one company, while the CAC 40 universe uses Yahoo Finance symbols.
- Decision: accept only Marketaux candidates ending in `.PA`, normalize common
  corporate suffixes for exact company-name/alias matching, and prefer a
  candidate symbol that exactly matches the universe ticker. Leave ambiguous
  or unmatched companies unresolved.
- Alternatives: select the first search result, accept any listing for the
  company, or derive a Marketaux symbol from the Yahoo ticker.
- Trade-offs: some companies remain unresolved without stronger provider data,
  but this avoids silently assigning an unrelated listing or instrument.

## 006 - RSS as a complementary news source
- Context: Marketaux offers structured financial news but its API key and quota
  limit collection; the project also needs a low-request path for French news.
- Decision: keep Marketaux optional and add a protocol-backed RSS provider,
  initially configured for the Les Echos Finance & Marches feed after the user
  confirmed authorization for automated metadata retrieval. Check the feed
  host's `robots.txt`, send a descriptive User-Agent, and do not fetch linked
  articles. Persist only title, summary, URL, source, publication/fetch times,
  and matched company metadata. Deduplicate by normalized URL and normalized
  title hash. Require a local ticker/ISIN association for Marketaux symbols;
  write uncertain candidates to a review CSV.
- Alternatives: use Marketaux alone, scrape article pages, or accept unverified
  symbol candidates.
- Trade-offs: RSS provides low-cost metadata but feed availability and site
  terms remain source-specific; summaries are kept only as supplied in RSS.
  Metadata-only storage supports provenance and citation without retaining
  full article text. Finnhub company-news is North America only and cannot
  cover the CAC 40 by itself.
