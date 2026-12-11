# AGENTS.md

## Project goal
`fin-agent` is a financial assistant agent that tracks CAC 40 stocks. It ingests market data (daily prices and volumes), financial news, and regulated company filings (earnings releases), then answers questions and produces a daily brief with cited sources.

This is a public portfolio project for AI Engineer / Applied AI / Forward Deployed Engineer roles. Priorities: reliability, measurable quality (evaluations), clean engineering, and clear documentation of trade-offs.

## Current scope (phase 1)
- Universe: the 40 CAC 40 stocks, defined in `data/universe/cac40.csv`.
- Daily OHLCV prices and volumes, stored as Parquet.
- Later phases (do NOT build them unless asked): news connector, filings connector, RAG, agent, API, deployment.

## Stack
- Python 3.12+, managed with `uv` (never use pip directly).
- pandas, pyarrow, duckdb, pydantic, typer, yfinance.
- Lint/format: `ruff`. Tests: `pytest`. Type hints required on public functions.
- Later: FastAPI, Docker, vector database, LLM provider, Google Cloud Run.

## Repository layout
- `src/finagent/universe.py`: loads and validates the CAC 40 universe.
- `src/finagent/market/base.py`: `MarketDataProvider` Protocol.
- `src/finagent/market/yahoo.py`: Yahoo Finance provider (yfinance).
- `src/finagent/storage.py`: Parquet storage with idempotent upserts.
- `src/finagent/validation.py`: data quality checks.
- `src/finagent/cli.py`: Typer CLI (`uv run finagent ...`).
- `tests/`: pytest tests mirroring `src/`.
- `docs/decisions.md`: architecture decision log.
- `data/raw/` and `data/parquet/` are git-ignored.

## Commands
- Install: `uv sync`
- CLI help: `uv run finagent --help`
- Tests: `uv run pytest`
- Lint/format: `uv run ruff check . && uv run ruff format .`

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

## Workflow rules for the agent
- Make small, incremental changes: one feature or fix at a time.
- Before large changes, explain the plan briefly and wait for confirmation.
- Do NOT add new dependencies without asking.
- Do NOT delete or rewrite existing data files or tests to make things pass.
- Run tests and linting after each change and report the results.
- Suggest a concise Conventional Commits message after each change.
- When a design choice is made, append an entry to `docs/decisions.md` (context, decision, alternatives, trade-offs).
- Do NOT invent data: the universe file must come from the official Euronext CAC 40 composition; if unsure, ask.

## Definition of done (per feature)
1. Code is typed, linted, and formatted.
2. Tests pass, including data quality checks where relevant.
3. README or `docs/decisions.md` updated if behavior or design changed.
4. No secrets or data files committed.

## Out of scope
Trading signals, order execution, real-time streaming, intraday data, investment advice. The agent summarizes and analyzes; it never gives buy/sell recommendations.
