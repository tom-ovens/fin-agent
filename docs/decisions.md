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

## 007 - Multi-source RSS collection and attribution
- Context: Marketaux's request quota is limited, and no single approved RSS feed
  provides complete coverage of CAC 40 companies and regulatory updates.
- Decision: support configured general, regulatory, and per-company RSS feeds
  behind one provider. Check robots rules, honor per-feed polling intervals,
  use conditional requests and per-host pacing, and require `terms_checked` to
  be enabled before ingestion. Keep publisher attribution supplied by the feed
  and record other feed names when near-time duplicates are merged.
- Alternatives: depend on one publisher, scrape linked articles, or discard
  duplicate source provenance.
- Trade-offs: Google News is configured only as a capped secondary source
  because it aggregates publishers and robots rules currently disallow its
  feed path. Aggregator attribution helps distinguish upstream publishers, but
  feeds contain titles and summaries only; coverage may be delayed or partial.
  RSS metadata is not a substitute for complete article text or a complete
  record of company news.

## 008 - RSS feed health, first-fetch backfill, and date fallback
- Context: an ingestion result with no new articles was indistinguishable from
  an empty feed, a parser/media-type problem, or entries filtered by dates,
  tagging, or deduplication.
- Decision: report health-check status, response details, freshness, and robots
  results for configured feeds. Treat an empty first response and every parser
  `bozo` condition as explicit errors. On a feed's first successful fetch,
  ignore `--since` so the feed's available window can be ingested; for later
  requests keep applying the requested date. Parse `published` before `updated`
  and, when neither yields a valid timestamp, use `fetched_at` and persist
  `date_estimated=true`. Store per-feed validators and successful-fetch
  metadata under the git-ignored `data/state/` directory.
- Alternatives: silently interpret zero entries as no updates, filter all
  first responses by `--since`, or drop undated items.
- Trade-offs: first-fetch ingestion may include older entries than requested,
  and estimated timestamps are not publication dates. Explicit status/counts
  and the `date_estimated` marker make those limitations visible and auditable.

## 009 - Store news independently of ticker matches
- Context: daily recaps need macroeconomic and market-wide context even when an
  article does not mention a CAC 40 company by name.
- Decision: retain all valid feed articles and treat entity matches as optional
  enrichment. Untagged coverage is an informational metric, not a validation
  failure. Store ticker, sector, and bilingual theme tags as list columns and
  use a hand-curated, validated exposure map as an explicit bridge between
  themes and companies. Query Marketaux without symbol filters so its global
  finance-news endpoint can include articles that have no CAC 40 entity.
- Alternatives: filter ingestion to articles matching a CAC 40 ticker, or retain
  only articles with a company entity.
- Trade-offs: the corpus includes unrelated market news, so retrieval must use
  structured tags and exposure metadata to prioritize relevant candidates.
  Exposure mappings are approximate hypotheses, not measured sensitivities;
  temporal coincidence between news and a move does not establish causation.

## 010 - Confirm factor symbols before ingestion
- Context: factor symbol conventions vary by provider, and an unverified symbol
  can represent a different market or a non-price instrument.
- Decision: use only the symbols the user confirmed after read-only Yahoo Finance
  discovery, store factor observations in a separate Parquet dataset, and omit
  the unconfirmed 10-year yield proxy. Use percentage returns for the confirmed
  index, commodity, FX, and volatility series; yield changes would use basis
  points if a yield series is later approved.
- Alternatives: infer symbols from stock tickers, select the first search
  result, or substitute a U.S. yield for a French yield without approval.
- Trade-offs: the factor set remains incomplete until a 10-year yield source is
  approved. Continuous futures can have roll effects, and provider values may
  be incomplete or revised.

## 011 - Trailing move scores and candidate-news windows
- Context: daily price changes need a comparable baseline, while a news match
  should explain why an item was surfaced without implying causality.
- Decision: calculate close-to-close changes from the previous observed session
  and compare each change with the mean and sample volatility of the preceding
  60 available changes, excluding the current observation. Do not forward-fill
  missing dates; leave z-scores unavailable until 60 prior changes exist.
  Retrieve candidate articles strictly after the previous observed close and
  through the current close at 17:30 Europe/Paris, ranking ticker matches ahead
  of sector matches and exposure-linked themes.
- Alternatives: use calendar-day windows, include the current move in its own
  baseline, or treat a same-day article as causal evidence.
- Trade-offs: data gaps can make an observed change span multiple sessions, and
  exposure relationships are approximate. Candidate relevance is a retrieval
  heuristic only, not a causal explanation.
