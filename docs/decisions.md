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

## 030 - Inspect PDF table structure without reindexing
- Context: PDF page text can lose table relationships; the ESEF XHTML index
  also flattens table rows and cells. Existing relevance judgments depend on
  indexed passage hashes.
- Decision: expose an opt-in, local, single-page PyMuPDF inspection that
  returns the existing page text and detected table cells and positions.
  Leave the production ingestion, source files, index and judgments unchanged
  until extraction quality and retrieval usefulness have been evaluated.
- Alternatives: replace the index immediately, process every page with a
  heavier layout model, or rely on plain text only.
- Trade-offs: this adds no dependency or model tokens and retains page
  provenance, but PyMuPDF can misdetect tables or misalign cells; extraction
  is not validated financial data and is not an OCR solution. Real corpus
  pages need source-based checks before adopting it in ingestion.

## 031 - Optional short pooled review
- Context: reviewing every pooled passage takes longer than the available time.
- Decision: offer a fixed queue of up to 60 currently unjudged question/hash
  pairs, selected deterministically by cycling through question types and
  questions, then by a hash-based ordering. Record its source pool IDs and
  selection method separately; reuse the existing judgment journal and undo.
  At an estimated 15 seconds per passage, 60 passages take about 15 minutes.
- Alternatives: shrink the original pools or continually replenish the queue.
- Trade-offs: this preserves full pools and prevents an endlessly growing task,
  but is not a representative sample. Many passages remain unjudged and the
  existing metrics remain provisional; the queue cannot determine a winner.
  The estimate excludes any extra time needed to inspect sources.

## 032 - Bounded, evidence-first assistant MVP
- Context: Phase 5 needs useful cited questions and a daily brief without an
  expensive evaluation or an autonomous multi-step model workflow.
- Decision: gather existing local price, news and filing evidence using fixed
  rules and BM25. Show evidence without a model by default. Allow an explicit
  OpenAI generation request with bounded excerpts and output; validate that
  every generated statement references known evidence IDs and show token usage.
  The brief covers up to five largest absolute stock moves and recent indexed
  related items, without claiming causality.
- Alternatives: autonomous tool calling, model-only answers, or extractive-only
  output. Trade-offs: this is cheaper and easier to inspect but is not an
  autonomous agent; coverage, reporting-period matching, excerpt truncation and
  factual support remain limitations. The user must verify citations. Limits on
  tokens are not a monetary spending cap, and user-initiated OpenAI requests
  send the question and evidence to the provider.

## 033 - Bounded public refresh for daily briefs
- Context: a selected day may lack local prices or documents, while live
  sources can be incomplete or temporarily unavailable.
- Decision: refresh missing prices, select the latest comparable closed session
  on or before the request, and query approved RSS and verified AMF issuers
  for the five movers in the seven-day window. Limit new attachments to five,
  defer unsupported or oversized PDFs, and report failures and both dates.
  Add selected passages to lexical search without rebuilding embeddings or
  altering frozen review judgments.
- Alternatives: require manual ingestion, refresh the whole universe and
  corpus, or use paid autonomous retrieval. Trade-offs: public requests can
  take time, historical feeds and filings may be incomplete, and newly indexed
  passages have no new dense vectors. Partial briefs remain explicitly labelled.

## 034 - Readable brief with market news and optional synthesis
- Context: a list of raw passages is difficult to read and mover-only news
  misses other financial developments.
- Decision: show named companies and a chart of the five largest comparable
  moves, with recent company coverage and cited financial headlines and source
  summaries. Tag general-feed news against the full universe while keeping
  per-company requests bounded to the movers. The local brief is free;
  AI-written synthesis remains optional and explicitly consented.
- Alternatives: a model-only report or ranking headlines as objectively
  important. Trade-offs: local text is template-based and market news is
  selected by recency, not importance; same-company coverage is not proof of
  causation. Feed availability and model factual accuracy remain limitations.

## 035 - Full market charts and unusual-move analysis
- Context: the daily brief must cover all available stock movements and flag
  unusual changes, not just the five largest percentages.
- Decision: display CAC 40 prices in EUR, chart all available losers and
  winners separately, and highlight every absolute z-score above 2. Use the
  existing preceding-60-return z-score and fetch up to 160 calendar days of
  missing prices when needed. Refresh related public sources for the five
  largest moves and all unusual scores. Require explicit consent for the
  AI-written brief; retain optional generation for individual questions.
- Alternatives: keep the five-mover chart or infer causes from co-occurring
  headlines. Trade-offs: wider refreshes can take longer and the model call
  costs money. Historical gaps, zero volatility and source limitations remain
  visible; source attribution is not independently verified. Prices are
  displayed in EUR by project convention, not by stored currency metadata.

## 036 - Summary-first daily brief
- Context: long movement charts and source excerpts bury the daily narrative.
- Decision: put the cited AI summary first, ask for concise connected prose,
  and show compact, side-by-side loss and gain charts with each z-score.
  Keep company coverage and market news in expandable sections; stack the
  charts on narrow screens.
- Alternatives: keep the full evidence ahead of the summary or omit supporting
  coverage. Trade-offs: sources require an extra click, and the bounded model
  output and available evidence still limit the detail and reliability of the
  narrative.

## 037 - Relevant daily news and mover history
- Context: five recent general headlines can include unrelated companies and
  omit relevant stories, while two articles per mover miss useful context.
- Decision: send all available report-day news matched by CAC 40 company
  aliases or tags and market-wide topic rules, plus the previous six days of
  news for the five largest moves and all |z| > 2 stocks. Prioritize mover
  coverage, deduplicate multi-company articles, and instruct the model not to
  discuss non-CAC 40 companies. RSS refresh returns all matching feed entries
  for the window rather than its usual result cap.
- Alternatives: keep only five headlines or add a paid model-based relevance
  classifier. Trade-offs: local rules and model instructions are imperfect;
  feed retention and availability limit coverage. Uncapped article counts
  increase token costs and may exceed the model's context window.

## 038 - Daily brief market overview
- Context: a stock-only brief lacks the broader index and market indicators.
- Decision: refresh the four user-confirmed Yahoo factors in the brief, retain
  their existing separate Parquet storage, and show the CAC 40's daily closes
  over the rolling year ending on the effective report date. Show the index
  change and existing 60-return z-score, plus VIX, EUR/USD and Brent levels and
  changes. Provide cited indicator evidence to the summary and label stale or
  missing observations and incomplete chart history. Exclude current-Paris-day
  non-CAC factor bars until the next day because those sessions may still be open.
- Alternatives: use static data or add a charting/provider dependency.
  Trade-offs: Yahoo history may be incomplete, factor closes have different
  market hours, and the continuous Brent future is not the spot price.

## 039 - Larger bounded summary output
- Context: the expanded daily brief exceeded the former 600-token completion
  limit and was rejected as incomplete.
- Decision: allow up to 1,600 completion tokens and request concise structured
  statements within the existing validation limits. Keep incomplete responses
  explicit and do not automatically repeat a truncated paid request.
- Alternatives: keep the previous limit or automatically retry truncated
  answers. Trade-off: longer generated answers can incur higher costs.

## 040 - Schema-constrained generated answers
- Context: valid JSON alone did not ensure that a generated brief matched the
  application answer schema.
- Decision: request strict structured output using the Pydantic answer schema
  and continue validating it and the cited IDs locally. Report safe validation
  error types without returning the generated content.
- Alternatives: rely on prompting or silently repair malformed output.
  Trade-off: the configured model must support strict structured outputs and the
  schema's string and array constraints; refusals and incomplete outputs still
  need explicit handling.

## 041 - Interactive daily-direction chart
- Context: users need to inspect individual CAC 40 closes and see daily
  indicator direction at a glance.
- Decision: color the index line and indicator values by their daily change,
  and let users inspect the nearest available daily close by pointer, touch or
  keyboard. Keep unavailable or unchanged moves neutral.
- Alternatives: add charting dependencies or more indicator charts. Trade-off:
  the chart shows observed closes, not interpolated values for non-trading days;
  color denotes direction rather than investment merit or risk.

## 042 - Inspectable generation exchange
- Context: users want to see the actual model input, output and complete
  supplied evidence rather than a fictional example.
- Decision: return successful OpenAI request and response bodies with the
  assistant result and show them and the evidence in collapsed sections.
  Exclude HTTP headers, including credentials, and do not persist the exchange.
- Alternatives: log requests on the server or reconstruct a simplified
  example. Trade-offs: the response is larger and exposes question and evidence
  text to the API client; failed requests retain the existing safe error handling.

## 043 - Separate market and news summaries
- Context: users want both market moves with related coverage and a brief
  summary of all relevant report-day news, including on busy days.
- Decision: generate the market summary once, then summarize report-day news
  in batches of up to eight articles. Require every batch's article IDs to be
  cited, show both sections and every provider exchange, and sum token usage.
- Alternatives: one bounded call that may omit stories. Trade-offs: additional
  calls increase latency and cost; a failed or incomplete batch fails the brief.
  Citation coverage cannot verify factual support, and source coverage and
  relevance filtering remain imperfect.

## 044 - Recover omitted news citations
- Context: a model can omit an article ID even when most of a news batch is
  valid, causing the whole daily brief to fail.
- Decision: retain cited statements, retry only omitted items once per batch,
  and explicitly list any still-unsummarized articles with source links.
  Include retry usage and exchanges in the reported totals and inspection UI.
- Alternatives: reject the entire brief or retry without a limit. Trade-offs:
  retries can increase cost and latency; incomplete summaries remain clearly
  identified, and provider or schema errors still fail explicitly.

## 045 - Refresh company-question filings
- Context: company questions searched only the existing index, and the AMF
  quarterly-reporting subtype could be skipped even when a Q1 release existed.
- Decision: recognize quarterly-reporting filings, and when no filing passage
  matches a question, refresh and index bounded AMF PDFs for the selected
  verified issuer. Recognized unambiguous quarter-and-year requests restrict
  filing titles to that period; all refreshes honor the Paris as-of cutoff.
  Reuse the brief's limits, indexing and shared lock without paid embeddings.
- Alternatives: require manual ingestion or always refresh every question.
  Trade-offs: missing filings add network latency, coverage and PDF extraction
  are limited, and heuristic period matching can miss ambiguous titles.

## 046 - Company price chart and historical news visibility
- Context: users need company price context and an explanation when older
  report-day news is missing from approved feeds.
- Decision: show a rolling-year company chart using stored or bounded Yahoo
  closes, without overwriting existing rows; report gaps and refresh failures.
  Keep the approved RSS sources and visibly explain missing historical coverage.
  Replace assistant checkboxes with explicit evidence-only and AI actions,
  retaining the privacy and cost notice.
- Alternatives: assume RSS is a historical archive, introduce a new news
  provider, or silently send every question to an AI model.
- Trade-offs: RSS cannot guarantee past coverage; price refresh adds latency,
  and the chart can remain incomplete when the source has gaps.

## 047 - Daily news-ingestion coverage state
- Context: a live news refresh and stored article metadata do not prove that
  every available article for a past Paris calendar day was ingested.
- Decision: store a per-day `full`, `partial`, or `none` news coverage state in
  `data/state/news-coverage.sqlite3`, with successful and failed source names,
  timestamps and a detail field. Live brief refreshes record `partial` when at
  least one enabled RSS feed succeeds and `none` when none succeeds; explicit
  `news-coverage --status full` or ingestion with `--coverage-status full`
  confirms complete end-of-day coverage. A full record is never downgraded by
  a later partial refresh.
- Alternatives: infer completeness from article counts or feed freshness, or
  silently treat every successful HTTP response as complete.
- Trade-offs: full coverage still depends on operator confirmation and the
  source window; it is not proof that every publisher published or that every
  external archive is complete. Partial and unavailable states remain visible
  in the API and daily brief UI.

## 048 - Structured filing context and period routing
- Context: plain page-text chunks lose financial table relationships and can
  mix filings from different reporting periods or metrics. The existing
  quarter filter handled only a subset of question forms.
- Decision: add optional section, table, and structured-text fields to filing
  page chunks and retrieval chunks. During PDF chunking, preserve detected
  table headers and rows as normalized source passages with company, period,
  page and table provenance. Prefix filing passages with section and parent
  context. Add deterministic English/French reporting-period parsing and
  metric-term query expansion before BM25 ranking.
- Alternatives: flatten every PDF page, rely on dense embeddings alone, or
  pass unfiltered document chunks to the model.
- Trade-offs: table detection can miss layouts or misalign cells, and old
  stored page chunks are not retroactively rewritten until re-ingestion or
  reindexing. Period metadata and heuristic metric expansion improve routing
  but do not replace source review or a future reranker.

## 049 - Incremental company filing archives
- Context: company questions previously stopped refreshing when any filing
  evidence existed, which prevented documents from another year or period
  from being discovered.
- Decision: every company question refreshes that issuer's supported AMF
  filings from 2023 through the selected as-of date. Search and extraction
  remain incremental: metadata already stored is reused, pending attachments
  are downloaded and indexed, and up to 100 pending attachments may be
  processed in one question. Known extracted filings are reused rather than
  downloaded again. Persist per-ticker archive state under
  `data/state/filings-archive.sqlite3`.
- Alternatives: refresh only the requested quarter or one-year window, or
  download the complete archive without caching.
- Trade-offs: network and extraction latency increase for first questions.
  Archives larger than one 100-document batch continue incrementally on later
  questions. Unsupported or oversized PDFs remain deferred, and retrieval
  still requires source and period verification.

## 050 - Metadata-only news evidence
- Context: RSS ingestion retains titles and summaries but deliberately does
  not fetch linked article bodies. Evidence cards and model context must not
  imply that they contain full-article reporting.
- Decision: add source name, publisher and `metadata_only` provenance to news
  evidence. Display these fields in the Assistant, and include them in the
  OpenAI evidence context. Instruct the model not to claim facts that appear
  only in a linked article and not in the supplied title or summary.
- Alternatives: fetch article bodies, omit source details, or silently treat
  summaries as complete reporting.
- Trade-offs: RSS evidence remains less complete than full-text news, but
  provenance and unsupported-claim risk are explicit. Adding article body
  ingestion still requires source-specific authorization and content terms.

## 051 - Deterministic multi-query hybrid retrieval
- Context: one literal Assistant query can miss a filing or news passage because
  the user phrase differs from source terminology, or combines company, period
  and metric in one sentence.
- Decision: create up to three deterministic query variants by expanding known
  French/English financial metric terms and adding ticker, company and reporting
  period. Run these variants through BM25 and fuse exact-parent passages with
  reciprocal-rank fusion. When cached or newly available small-model vectors
  cover the ticker, add dense rankings to the same RRF fusion. Return BM25-only
  evidence with an explicit fallback warning when OpenAI or ticker vectors are
  unavailable.
- Alternatives: send one long query, use an OpenAI query-rewriter for every
  answer, or add dense retrieval before validating it.
- Trade-offs: the deterministic variants can add redundant retrieval noise, and
  dense query embedding calls may incur API usage. RRF deduplicates parent
  passages and remains auditable, while diagnostics show whether dense vectors
  were used or skipped.

## 052 - Cached Gold-only retrieval evaluation
- Context: the pilot question file already contains Gold parent passage IDs,
  but there was no cached-only command for repeatable baseline measurements.
- Decision: add `evaluate-gold` to calculate Hit@1, Recall@5, Recall@10, MRR,
  nDCG@10 and ticker/as-of filter violations against the pilot Gold IDs.
  Run BM25 and deterministic multi-query BM25 without API calls. Add cached
  dense/multi-query-hybrid results only when cached small-model vectors exist.
  Report empty-Gold questions with candidates separately.
- Alternatives: require paid embeddings for every run, mix unreviewed gold
  proposals into metrics, or compare variants from different corpora.
- Trade-offs: the 30 pilot labels are not reviewed and cannot establish a
  model winner. Missing dense-vector files and corpus changes make baseline
  results incomplete. The command establishes a reproducible local starting
  point, not a production quality threshold.

## 053 - Continuous integration and local-data tests
- Context: the project had no CI, and some tests read the git-ignored `data/`
  corpus. Their result depended on the developer's local index (an ESEF audit
  test failed on a partial local corpus), so `pytest` was not reproducible.
- Decision: add a GitHub Actions workflow running `uv sync --locked`,
  `ruff check`, `ruff format --check` and `pytest` on Python 3.12, plus a web job
  running `npm ci`, `typecheck` and `build`. Tests that read `data/` carry a
  `local_data` pytest marker and are deselected by default; run them explicitly
  with `uv run pytest -m local_data` against a full local corpus. Their
  assertions are unchanged.
- Alternatives: skip when files are missing only (does not cover partial
  corpora), commit a corpus snapshot to the repository, or keep no CI.
- Trade-offs: CI does not check corpus-level invariants or retrieval quality,
  because the corpus is not versioned. An evaluation gate needs a separate,
  small versioned fixture corpus and is deferred.

## 054 - Gold IDs resolved to ranked parent IDs
- Context: rankings return parent IDs (`filing#pN#cK`), but the reviewed
  `gold-v1` set mixes parent IDs with passage IDs (`chunk:<hash>`): 116 of its
  143 IDs are passage IDs. Those could never match a ranked ID, yet they counted
  in the Recall denominator, so the frozen baseline (Recall@5 0.117) measured
  the label format more than retrieval.
- Decision: before scoring, `evaluate-gold` replaces each passage ID by its
  parent IDs and deduplicates; parent IDs are kept. IDs found in neither form
  stay in the Gold set, count as missed, and are reported as unresolved.
- Alternatives: rank passages instead of parents (changes every retrieval
  variant), or drop passage IDs from Gold (loses reviewed evidence).
- Trade-offs: several reviewed passages of one parent now count once, so
  Recall is measured per parent passage. Results before this change are not
  comparable with results after it.

## 055 - Gold migration across chunker versions
- Context: passage IDs hash the passage text and its context. Commit 6f433a1
  (structured tables, period routing) changed chunking, but `index-chunks`
  only adds deferred ESEF packages to an existing index, so the index used to
  freeze `gold-v1` still held passages from the chunker at ba8ff88. Rebuilt
  with the current chunker, 0 of the 143 Gold IDs exist; rebuilt with the ba8ff88
  code from the same raw filings, all EssilorLuxottica Gold IDs are reproduced.
- Decision: freeze the text, source record and page of every reproducible Gold
  passage in `data/eval/gold_v1_passages.jsonl` (generated with
  `scripts/snapshot_gold_passages.py` from a ba8ff88 worktree). `finagent
  migrate-gold` maps each Gold passage to current passages of the same source
  page when at least 80% of the tokens of one lie in the other, writes a new
  set `frozen_gold_v1_1.jsonl` with `mapping_reviewed: false`, a per-ID mapping
  file and a Markdown review report. `frozen_gold_v1.jsonl` is never modified.
- Alternatives: evaluate only the old chunker (the current pipeline stays
  unmeasured), or relabel from scratch (most reliable, several hours of review).
- Trade-offs: token overlap can map a split table row that does not hold the
  answer, or miss a passage whose text extraction changed; near misses are
  listed for review. News Gold whose items are no longer stored cannot be
  migrated and are reported as lost.

## 056 - Answer-level evaluation
- Context: retrieval metrics do not show whether the assistant answers,
  abstains, cites the Gold evidence, or states figures absent from its sources.
- Decision: `finagent evaluate-answers` answers every Gold question through the
  production path (`question_evidence`, then `answer_with_evidence`) and
  records: answer rate on answerable questions, abstention accuracy on the
  questions without Gold, whether a Gold passage reached the model and was
  cited, and numbers in statements that do not appear in the cited sources.
  `--judge` adds one structured LLM call per answer grading each statement as
  supported, partially supported or unsupported by its cited evidence
  (`FINAGENT_JUDGE_MODEL`, defaulting to the generation model). The command
  prints an offline estimate and makes no model call without `--confirm-paid`.
  Per-question results go to the git-ignored `data/cache/answer_eval/`.
- Alternatives: judge-only evaluation, reference answers written by hand, or
  no answer-level metrics.
- Trade-offs: the number check is a proxy that also flags rounding and unit
  conversion; a judge from the same model family can be lenient with its own
  outputs; one run per question does not measure sampling variance. With 29
  questions, the results show failure modes, not a significant score.

## 057 - Incremental index-chunks covers new sources, plus --rebuild
- Date: 2026-12-24
- Decision: on an existing index, `index-chunks` now indexes every stored
  filing and news item that has no source alias yet, instead of only deferred
  ESEF packages. `--rebuild` builds the full corpus first and only then
  replaces `retrieval_chunks.parquet` and `chunk_sources.parquet`.
- Why: newly extracted filings were silently left out of an existing index, and
  the only way to pick up a chunker change was to delete the files by hand.
  This is how gold-v1 came to be frozen on an index mixing two chunker versions.
- Alternatives: always rebuild (slow on the full corpus), or compare content
  hashes per filing to detect re-extracted documents.
- Trade-offs: a filing that is re-extracted under the same ID is not re-indexed
  incrementally; use `--rebuild` after re-extraction or a chunker change.
  Embeddings are keyed by content hash, so a rebuild reuses cached vectors.
