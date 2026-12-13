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

## 012 - Info-Financiere as the canonical regulated-filings source
- Context: BDIF RSS categories are useful notifications but do not expose
  dedicated subscriptions for every filing class, and issuer identities must
  be reconciled before records can be attributed to CAC 40 tickers.
- Decision: use the Info-Financiere API for metadata search and full-record
  retrieval, with BDIF RSS reserved for notifications. Join issuers by exact
  ISIN and require an exact normalized issuer-name match before marking AMF
  coverage verified. Keep `amf_verified`, `amf_unverified`, and `ir_only`
  coverage explicit; ingest only verified issuers and show uncovered tickers
  in validation output. Permit explicit `--approve ISIN` only after a candidate
  exists and has been reviewed; record the approval in the reconciliation note.
  The designated IR-only issuers are not eligible for this override.
- Alternatives: use RSS as the filing archive, infer a match from ticker/name
  similarity, or omit companies without AMF records from coverage reporting.
- Trade-offs: conservative reconciliation leaves some issuers for manual review
  or IR-only collection, and filing coverage is incomplete until those sources
  are onboarded. The review CSV preserves candidate evidence without guessing.

## 013 - Page-aware filing extraction with PyMuPDF
- Context: PDF text extraction must preserve physical page citations, while
  sampled table and multi-column layouts were not reliably reconstructed by
  either tested extractor.
- Decision: use PyMuPDF 1.x for page-level text and printed page labels, split
  long pages into bounded chunks, and flag low-text pages without OCR or table
  reconstruction. Keep XHTML/XBRL packages unchanged in raw storage and defer
  their structured extraction to phase 3b.
- Alternatives: use pypdf, add OCR/table extraction, or flatten each PDF into
  one unpaginated text document.
- Trade-offs: page-level chunks support citations but do not make tabular data
  dependable; scanned PDFs remain low-text until a separately approved OCR
  approach is designed.

## 014 - Legal-name evidence for AMF reconciliation
- Context: exact-ISIN AMF candidates for four issuers did not match their short
  universe names, and fuzzy name matching was explicitly rejected.
- Decision: record sourced legal names and source URLs in the universe; propose
  AMF verification only when the current ISIN is exact, the AMF LEI is
  consistent with the GLEIF entity, and the legal name matches after simple
  normalization. Keep proposals pending until owner approval. Apply only the
  explicitly approved LVMH mapping.
- Alternatives: fuzzy name similarity, stripping arbitrary words, or marking
  every exact-ISIN candidate verified.
- Trade-offs: evidence is auditable and avoids speculative aliases, while the
  four proposed coverage upgrades remain unapplied until reviewed.

## 015 - Airbus IR access blocked; SEC integration deferred
- Context: Airbus site terms prohibit extracting/reusing content without
  authorization. SEC EDGAR was approved as a future source, but SEC API
  documentation could not be retrieved in this environment and
  `SEC_USER_AGENT` is not configured.
- Decision: keep Airbus disabled with `terms_checked: false` and an
  authorization-required note; do not fetch, poll, or ingest Airbus IR content
  or link historical EADS/SES World Skies AMF records. Keep SEC company entries
  disabled and defer the provider and endpoint configuration.
- Alternatives: scrape issuer pages, use SEC HTML/Atom, or configure
  undocumented JSON endpoints.
- Trade-offs: no SEC ingestion is available yet; endpoint use can resume after
  documented API behavior is verified with a compliant User-Agent.

## 016 - Apply approved legal-name AMF mappings
- Context: owner review approved the four exact-ISIN proposals for Hermès,
  Michelin, Saint-Gobain, and Veolia, based on consistent AMF/GLEIF LEIs and
  official legal-name evidence.
- Decision: mark those four mappings `amf_verified` and record explicit
  approval notes in the universe. Keep Michelin's historical
  `FR0000121261` records separate from its current `FR001400AJ45` mapping.
- Alternatives: leave all four unverified pending further review, or merge
  historical records by company name.
- Trade-offs: coverage now includes 37 AMF-verified issuers; this is an
  explicit owner-approved exception to automatic short-name matching, not
  fuzzy matching.

## 017 - Continue filing ingestion when an attachment is missing
- Context: a broad Info-Financiere ingest returned one HTTP 404 for an
  attachment while valid filings for other issuers remained available.
- Decision: retain the filing metadata with `extraction_status: pending`,
  report the missing URL, and continue processing the batch. Other HTTP errors
  and unexpected response schemas still fail loudly.
- Alternatives: abort the whole batch, or silently omit the filing.
- Trade-offs: the Parquet dataset can be partially extracted, but preserves
  the metadata for coverage and retry on a later ingest.

## 018 - Exclude filing availability notices and liquidity-contract reports
- Context: broad title matching classified availability notices and
  half-year liquidity-contract notices as financial reports during the 2026
  bulk ingest.
- Decision: exclude these title patterns from the supported v1 financial filing
  types; preserve the original attachments in raw storage.
- Alternatives: classify from the AMF subtype alone, or retain notices as
  financial reports.
- Trade-offs: supported filing counts are narrower, but do not imply that
  administrative notices are financial statements. Fewer filings are
  normalized, but administrative notices are not included in the supported v1
  Parquet corpus.

## 019 - Deterministic financial facts with offline Arelle
- Context: phase 3b-1 needs reproducible numeric facts from local ESEF packages
  while preserving exact XBRL provenance and avoiding network access in
  extraction and tests.
- Decision: pin `arelle-release==2.48.1` behind the `XbrlFactExtractor`
  protocol. Parse packages with Arelle in strict offline mode using the
  git-ignored `data/raw/taxonomies/arelle/` cache; fail explicitly when a
  taxonomy resource is missing. Store all numeric source facts in
  `xbrl_facts_raw.parquet` and exact-QName registry matches in
  `financial_facts.parquet`. Preserve `Decimal` values, source transforms,
  complete dimensions, and filing/fact locators. Store dimensional facts but
  exclude them from default queries. Keep issuer-extension and adjusted
  mappings distinct and flagged `reviewed: false`; leave TotalEnergies
  operating result unmapped.
- Alternatives: implement Inline XBRL parsing and taxonomy handling locally,
  or allow extraction to fetch taxonomy resources on demand.
- Trade-offs: Arelle adds a sizeable dependency and the offline taxonomy cache
  requires maintenance, but transformations and XBRL semantics are not
  reimplemented and runs remain deterministic. Facts are limited to concepts
  present in local packages and reviewed registry mappings; press-release
  quarter/half-year figures and guidance remain outside this phase.

## 020 - Separate financial metric concepts and prevent implicit collisions
- Context: Sanofi's sale-of-goods revenue and other revenue were both mapped
  to `revenue`, while several issuer-specific measures must remain distinct
  from generic IFRS metrics.
- Decision: give Sanofi's concepts separate `net_sales` and `other_revenue`
  keys, without computing a total when `ifrs-full:Revenue` is absent. Require
  a unique concept per ticker/metric mapping unless an explicit
  `allow_multiple_concepts` exception is configured. Carry registry notes into
  `facts-show`, including TotalEnergies' excise-tax distinction. Use
  `ifrs_extension` for the two LVMH operating-result concepts that are company
  extensions, and keep them `reviewed: false`.
- Alternatives: aggregate Sanofi concepts under one key, or retain an
  ambiguous shared key and document the distinction only in prose.
- Trade-offs: queries use more precise metric keys and cannot silently
  conflate measures; intentional multi-concept metrics require a visible
  exception and explicit downstream interpretation.

## 021 - Share LVMH metric key with conflict validation
- Context: two LVMH extension concepts have the same English taxonomy label
  and the same FY2025 sample value (17,099,000,000 EUR), but separate fact
  locators. The recurring operating-result mapping was approved for review.
- Decision: mark `lvmh_recurring_operating_result` as `reviewed: true`. Map
  both associates-and-joint-ventures concepts to `lvmh_operating_result` using
  the explicit `allow_multiple_concepts` exception, while retaining each
  source fact and locator. Validation reports an
  error if mapped concepts differ in value for the same filing, ticker,
  metric, period, context, and unit. The source row around line 65941 is
  labeled “Résultat opérationnel”, preceded by “Autres produits et charges
  opérationnels” and followed by “Coût de la dette financière nette”.
- Alternatives: keep separate metric keys, or collapse the concepts and
  discard one locator.
- Trade-offs: one query key reflects their identical FY2025 sample values,
  while preserving source evidence and detecting divergence in other periods.

## 022 - Approve the LVMH operating-result mapping
- Context: the French row label “Résultat opérationnel”, between “Autres
  produits et charges opérationnels” and “Coût de la dette financière nette”,
  was confirmed for the FY2025 fact.
- Decision: name the shared metric `lvmh_operating_result`, retain basis
  `ifrs_extension`, and set both mapped LVMH concepts to `reviewed: true`.
  Keep the concepts and locators as separate facts under the existing
  `allow_multiple_concepts` exception; retain validation for divergent values.
- Alternatives: keep a more verbose metric key, or split the concepts back
  into separate metrics.
- Trade-offs: the concise key reflects the confirmed row label while source
  concept distinctions, locators, and conflict detection remain explicit.

## 023 - Retrieval baseline with DuckDB and OpenAI embeddings
- Context: phase 4 needs a reproducible retrieval baseline over the stored
  filing, news, PDF and local ESEF text corpora. The provider and vector-store
  decisions are constrained by Windows/Docker portability and the existing
  DuckDB/Parquet stack.
- Decision: keep DuckDB/Parquet and brute-force cosine search; do not add a
  dedicated vector database or reranker in phase 4-1. Chunk text at roughly
  400 tokens with 50-token overlap, retain low-text and boilerplate candidates,
  and preserve document/page/source URL provenance on every passage.
- Decision: use reciprocal-rank fusion by default with k=60, filtering ticker,
  document type and as-of date before ranking. Apply as-of as the inclusive end
  of the Europe/Paris calendar day. Untagged news are excluded by default unless
  `--include-untagged` is set.
- Decision: use `text-embedding-3-small` for the full corpus. Use
  `text-embedding-3-large` only for gold documents plus a deterministic random
  sample because a full-corpus large-model estimate exceeds the $2 budget.
  Cache vectors by `(model_id, chunk_content_hash)` and use no paid call twice.
- Alternatives: LanceDB or Chroma, local BGE-M3 embeddings, and a reranker.
- Trade-offs: DuckDB avoids a new dependency and can scan the current corpus
  quickly, while exact duplicate attachments are indexed once with all filing
  aliases retained for citations and filters.

## 024 - Park the retrieval label review and index deferred filings separately
- Context: the provisional pilot ran `text-embedding-3-small` on the full
  30,900-chunk corpus and `text-embedding-3-large` on 541 gold/random-sample
  texts. It therefore cannot establish a valid small-versus-large winner.
- Decision: park the label and model review until a purpose-built evaluation UI
  exists. Keep pilot labels as `reviewed: false`, keep the failure review
  append-only, and do not treat hybrid RRF as validated.
- Before model selection: review every label in the UI, run the large model on
  the full corpus, re-estimate the cost first, and rerun all variants on the
  exactly same indexed corpus. Small-vs-large can then be compared fairly.
- Phase 4-2 is index-only: process 37 deferred ESEF packages, leave the 1
  non-ESEF ZIP unprocessed, and make no paid API call or embedding.

## 025 - FastAPI and TypeScript for the phase 5 search demo
- Context: the project needed one local, user-operated screen to search the
  existing corpus without entering agent or evaluation workflows yet.
- Decision: use FastAPI for typed read-only HTTP endpoints and React with Vite
  and strict TypeScript for the local web frontend. Keep the backend on
  `127.0.0.1:8000` and restrict CORS to `http://localhost:5173`.
- Alternatives: server-rendered HTML, a notebook-only demo, or adding a UI
  component library.
- Trade-offs: FastAPI gives typed Pydantic models and an easy future evaluation
  API; React/Vite gives a clean beginner-readable base for later screens.
  This one-screen demo is intentionally not the evaluation UI or the full
  agent, and BM25 performance remains measured before further product features.

## 026 - Open indexed local source files through the API
- Context: browsers block links from the web demo to `file://` documents.
- Decision: serve indexed local PDFs and ESEF archives through a read-only
  chunk-specific endpoint, restricted to files under `data/raw/filings`.
  PDFs open inline with page anchors; ZIP/XBRI archives download. Keep external
  source links unchanged.
- Alternatives: asking users to open local paths manually, or exposing a static
  directory. Trade-off: the endpoint requires the local backend, but avoids
  exposing arbitrary files and preserves the original indexed source URL.

## 027 - Append-only evaluation review UI
- Context: pilot labels are unreviewed and the small/full-corpus versus
  large/541-text pilot comparison cannot select a model. Reviewers need the
  actual passages and citations before changing effective labels.
- Decision: add an Evaluation screen to the existing local React/FastAPI demo.
  Keep the pilot file immutable; append verdict snapshots and user questions
  to separate tracked JSONL files. The latest verdict for a question determines
  its effective gold IDs, while all previous verdicts remain in the journal.
  Display every passage belonging to a gold parent; reject the whole parent or
  retain individual passages as explicit extra gold IDs.
- Decision: use live BM25, dense and hybrid rankings with explicit filtered
  vector coverage. Metrics and failing filters use cached query vectors only
  and report unavailable questions; selecting a dense/hybrid variant for an
  individual question may create its missing query vector. Never create corpus
  embeddings during review. Use the inclusive Paris calendar day for cutoffs.
- Alternatives: edit pilot labels in place, run batch embeddings automatically,
  or add an evaluation service/database. Trade-offs: JSONL is transparent and
  preserves history, but the local UI is not a multi-user database; metrics can
  take minutes and variants with missing vectors cannot be fairly compared.

## 028 - Review gold independently of search comparison
- Context: gold passages describe valid evidence regardless of which retrieval
  method might find them. Automatically loading rankings delayed label review.
- Decision: load gold without ranking and run comparison only on request.
  Keep passage search available to discover potential additional gold.
- Alternative: always show a default ranking. Trade-off: reviewers must opt in
  to comparison, but can review and save even if retrieval fails or is slow.

## 029 - Pooled relevance judgments
- Context: fixed pilot golds were unreviewed and could miss valid answers.
  The reviewer needs to assess evidence independently of retrieval rankings.
- Decision: freeze append-only pools from several cached-only retrieval
  variants plus legacy proposals, deduplicate by content hash and judge one
  shuffled passage at a time without displaying method, rank or score.
  Append judgments by question and hash; an undo appends a null-label
  tombstone. Keep question flags separate and retain legacy gold metrics.
- Decision: compute strict (yes) and lenient (yes or partial) scores from each
  variant's frozen ranks. Report unjudged counts and the displayed figures
  obtained by treating unjudged passages as nonrelevant. Pool recall uses
  judged relevant passages as its denominator; questions without one are
  excluded from recall and nDCG and their sample size is shown.
  Duplicate content in one ranking counts once at its best original rank;
  precision divides by the cutoff even when fewer results are returned.
- Alternatives: fixed gold-only review or automatic relevance labels.
  Trade-offs: pools are biased toward their contributing methods and cached
  vector coverage, can miss answers, and judged-pool recall is not guaranteed
  to be a lower bound on corpus recall. Neither no judged yes nor all rejected
  candidates proves that the corpus cannot answer. No threshold is selected.
