# AGENTS.md

## Project goal
`fin-agent` is a financial assistant that tracks CAC 40 stocks. It ingests market data (daily prices and volumes, market factors), financial news, and regulated company filings (earnings releases, ESEF annual reports), then answers questions and produces a daily brief with cited sources.

This is a public portfolio project for AI Engineer / Applied AI / Forward Deployed Engineer roles. Priorities: reliability, measurable quality (evaluations), clean engineering, and clear documentation of trade-offs.

## Current scope
- Phases 1-4 are built: universe, prices and factors, news (RSS, Marketaux), AMF filings, XBRL facts, retrieval (BM25, dense, hybrid) and the evaluation tooling.
- Phase 5 is an MVP: a FastAPI backend and React frontend serve the Assistant and the daily brief, using deterministic retrieval followed by one generation step (not an autonomous multi-step agent).
- Phase 6 (Docker, Cloud Run, observability, CI evaluation gate) is not built; do NOT build it unless asked. Basic CI (lint, format, tests, web build) exists.
- See `docs/overview.md` for the architecture and current results, and `docs/ROADMAP.md` for the plan.

## Stack
- Python 3.12+, managed with `uv` (never use pip directly).
- pandas, pyarrow, duckdb, pydantic, typer, yfinance, httpx, feedparser, pymupdf, arelle-release (pinned), fastapi, uvicorn.
- Frontend: React + TypeScript + Vite in `web/`.
- Lint/format: `ruff`. Tests: `pytest`. Type hints required on public functions.
- LLM and embeddings: OpenAI (optional, `OPENAI_API_KEY`). Later: Docker, Google Cloud Run.

## Repository layout
- `src/finagent/universe.py`: loads and validates the CAC 40 universe.
- `src/finagent/market/`: `MarketDataProvider` Protocol, Yahoo provider, market factors.
- `src/finagent/storage.py`: Parquet storage with idempotent upserts.
- `src/finagent/validation.py`: data quality checks.
- `src/finagent/moves.py`, `exposures.py`, `news/candidates.py`: daily moves (z-scores) and candidate news.
- `src/finagent/news/`: RSS and Marketaux providers, entity/theme tagging, storage, coverage.
- `src/finagent/filings/`: AMF info-financiere connector, archives, PDF extraction, reconciliation.
- `src/finagent/facts/`: offline Inline XBRL fact extraction and the metric registry.
- `src/finagent/retrieval/`: chunking, ingestion, embeddings, search, query routing, evaluation.
- `src/finagent/assistant.py`, `generation.py`, `brief_*.py`: evidence assembly, cited generation, daily brief.
- `src/finagent/api/`: FastAPI app, assistant service and evaluation/review endpoints.
- `src/finagent/cli.py`: Typer CLI (`uv run finagent ...`).
- `web/`: React frontend (Assistant and Evaluation pages).
- `config/`: feeds, filing sources, metrics registry, themes.
- `tests/`: pytest tests mirroring `src/`.
- `data/universe/`: tracked reference data. `data/eval/`: tracked evaluation sets and append-only review journals.
- `data/raw/`, `data/parquet/`, `data/state/`, `data/cache/embeddings/` are git-ignored.
- `docs/decisions.md`: architecture decision log.

## Commands
- Install: `uv sync`
- CLI help: `uv run finagent --help`
- Tests: `uv run pytest` (tests marked `local_data` read the git-ignored corpus and are deselected by default; run them with `uv run pytest -m local_data`)
- Lint/format: `uv run ruff check . && uv run ruff format .`
- Frontend: `cd web && npm ci && npm run typecheck && npm run build`
- CI: `.github/workflows/ci.yml` runs the same lint, format, test and web checks.

## Architecture rules
- Every external data source sits behind an interface (Protocol) so providers can be swapped without touching business logic.
- Ingestion must be idempotent: re-running never creates duplicates (key: `ticker, date`).
- Keep raw data separate from normalized data. Never modify raw files.
- Store provenance for every news item and filing (source, URL, fetched_at, published_at) so the agent can cite sources and deduplicate.
- For news, store titles, summaries, URLs and metadata only, not full copyrighted article text, unless the source terms allow it.
- Business logic is pure and testable. Network calls are isolated in providers.

## Data quality rules
- Prices and volumes must be non-negative; no duplicate `(ticker, date)`.
- All universe tickers must be present after ingestion; flag gaps larger than 5 business days.
- Checks live in `validation.py`, are covered by tests, and are exposed via a `validate` CLI command.
- Use timezone-aware timestamps (UTC internally, Europe/Paris for display).

## Code conventions
- Small, focused functions and modules. Explicit over clever.
- Pydantic models for structured data crossing module boundaries.
- Use `logging` in library code; `typer.echo` only in the CLI.
- Retries with backoff on API calls; fail loudly on unexpected schemas.
- Never hardcode secrets. Use environment variables, documented in `.env.example`. Never commit `.env`.
- Every new connector or function needs at least one test. Mock network calls.
- Tests that need the local `data/` corpus must carry the `local_data` marker.

## Workflow rules for the agent
- Make small, incremental changes: one feature or fix at a time.
- Before large changes, explain the plan briefly and wait for confirmation.
- Do NOT add new dependencies without asking.
- Do NOT delete or rewrite existing data files or tests to make things pass.
- Run tests and linting after each change and report the results.
- Suggest a concise Conventional Commits message after each change.
- When a design choice is made, append an entry to `docs/decisions.md` (context, decision, alternatives, trade-offs).
- Never edit `data/eval/pilot_questions.jsonl` or `frozen_gold_v1.jsonl`; review journals are append-only.
- Paid API calls (embeddings, generation) require an estimate and explicit user confirmation first.
- Do NOT invent data: the universe file must come from the official Euronext CAC 40 composition; if unsure, ask.

## Definition of done (per feature)
1. Code is typed, linted, and formatted.
2. Tests pass, including data quality checks where relevant.
3. README or `docs/decisions.md` updated if behavior or design changed.
4. No secrets or data files committed.

## Out of scope
Trading signals, order execution, real-time streaming, intraday data, investment advice. The agent summarizes and analyzes; it never gives buy/sell recommendations.
