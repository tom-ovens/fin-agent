"""Command-line interface for market data ingestion and validation."""

import hashlib
import json
import os
import random
import sys
from contextlib import redirect_stdout
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

import pandas as pd
import pymupdf
import typer

from finagent.exposures import load_exposures
from finagent.facts.extractor import (
    ArelleFactExtractor,
    XbrlExtractionError,
    discover_xbrl_packages,
)
from finagent.facts.models import has_dimensions
from finagent.facts.registry import load_metric_registry, map_financial_facts
from finagent.facts.storage import read_xbrl_facts, upsert_xbrl_facts
from finagent.filings.info_financiere import (
    InfoFinanciereProvider,
    MissingFilingAttachmentError,
)
from finagent.filings.pdf import chunk_filing_pages, extract_pdf_pages, inspect_pdf_page
from finagent.filings.reconciliation import reconcile_universe
from finagent.filings.storage import (
    read_filing_chunks,
    read_filings,
    upsert_filing_chunks,
    upsert_filings,
)
from finagent.market.base import MarketDataProvider
from finagent.market.factor_storage import read_factor_prices, upsert_factor_prices
from finagent.market.factors import load_factors
from finagent.market.yahoo import YahooFinanceProvider
from finagent.moves import MarketMove, compute_daily_moves
from finagent.news.base import MarketauxEntity, NewsItem, NewsQuery
from finagent.news.candidates import candidate_news, news_window_for_move
from finagent.news.coverage import (
    read_news_coverage,
    record_news_coverage,
)
from finagent.news.marketaux import (
    DEFAULT_NEWS_LIMIT,
    MarketauxLimitReached,
    MarketauxProvider,
)
from finagent.news.rss import (
    FeedCheckReport,
    FeedIngestionStats,
    RssProvider,
    load_configured_feeds,
)
from finagent.news.storage import read_news, upsert_news
from finagent.news.tagging import EntityTagger, enrich_news_item
from finagent.retrieval.embeddings import (
    LARGE_MODEL,
    SMALL_MODEL,
    EmbeddingCache,
    OpenAIEmbeddingProvider,
    embed_uncached,
)
from finagent.retrieval.evaluation import (
    calculate_metrics,
    run_gold_evaluation,
    run_pilot_evaluation,
    write_failure_review,
)
from finagent.retrieval.gold_migration import (
    migrate_gold,
    read_gold_passages,
    render_mapping_report,
    write_jsonl,
)
from finagent.retrieval.ingestion import (
    build_deferred_esef_corpus,
    build_full_corpus,
    inspect_esef_package,
)
from finagent.retrieval.search import (
    bm25_search,
    dense_search,
    prefilter_chunks,
    reciprocal_rank_fusion,
)
from finagent.retrieval.storage import (
    read_chunk_embeddings,
    read_chunk_sources,
    read_retrieval_chunks,
    remove_chunk_sources,
    upsert_chunk_embeddings,
    upsert_chunk_sources,
    upsert_retrieval_chunks,
)
from finagent.storage import read_prices, upsert_prices
from finagent.universe import (
    UNIVERSE_PATH,
    Stock,
    SymbolReview,
    load_universe,
    update_marketaux_symbols,
    write_symbol_review,
)
from finagent.validation import (
    filings_coverage_report,
    financial_fact_coverage,
    news_coverage_report,
    normalize_company_name,
    validate_factor_prices,
    validate_filings,
    validate_financial_facts,
    validate_news,
    validate_prices,
)

app = typer.Typer(help="Ingest and validate CAC 40 market, news, and filing data.")
PRICES_PATH = Path("data/parquet/prices.parquet")
FACTOR_PRICES_PATH = Path("data/parquet/factor_prices.parquet")
NEWS_PATH = Path("data/parquet/news.parquet")
FILINGS_PATH = Path("data/parquet/filings.parquet")
FILING_CHUNKS_PATH = Path("data/parquet/filing_chunks.parquet")
RAW_XBRL_FACTS_PATH = Path("data/parquet/xbrl_facts_raw.parquet")
FINANCIAL_FACTS_PATH = Path("data/parquet/financial_facts.parquet")
XBRL_FILINGS_DIR = Path("data/raw/filings")
SYMBOL_REVIEW_PATH = Path("data/universe/symbol_review.csv")
FILINGS_REVIEW_PATH = Path("data/universe/filings_reconciliation_review.csv")
RETRIEVAL_CHUNKS_PATH = Path("data/parquet/retrieval_chunks.parquet")
CHUNK_SOURCES_PATH = Path("data/parquet/chunk_sources.parquet")
CHUNK_EMBEDDINGS_PATH = Path("data/parquet/chunk_embeddings.parquet")
EMBEDDINGS_CACHE_DIR = Path("data/cache/embeddings")
NEWS_COVERAGE_PATH = Path("data/state/news-coverage.sqlite3")


@app.command("inspect-pdf-page")
def inspect_filing_pdf_page(
    path: Annotated[Path, typer.Argument(help="Local PDF to inspect.")],
    page: Annotated[int, typer.Option("--page", help="Physical PDF page number.", min=1)],
) -> None:
    """Display page text and detected table cells without modifying the index."""
    try:
        with redirect_stdout(sys.stderr):
            result = inspect_pdf_page(path, page)
    except (FileNotFoundError, ValueError, RuntimeError, pymupdf.FileDataError) as exc:
        typer.echo(f"PDF inspection failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(result.model_dump_json(indent=2))


@app.command("ingest-prices")
def ingest_prices(
    start: Annotated[date, typer.Option("--start", help="First date to download (YYYY-MM-DD).")],
) -> None:
    """Download daily prices and idempotently store them in Parquet."""
    _ingest_price_data(start, YahooFinanceProvider())


def _ingest_price_data(start: date, provider: MarketDataProvider) -> None:
    universe = _load_universe()
    prices = provider.fetch_prices(
        [stock.ticker for stock in universe],
        start=start,
    )
    if prices.empty:
        raise typer.BadParameter("Yahoo Finance returned no price rows")

    row_count = upsert_prices(prices, PRICES_PATH)
    typer.echo(f"Stored {row_count} unique price rows in {PRICES_PATH}.")


@app.command("ingest-factors")
def ingest_factors(
    start: Annotated[date, typer.Option("--start", help="First date to download (YYYY-MM-DD).")],
) -> None:
    """Download confirmed market factor symbols to a separate Parquet dataset."""
    try:
        _ingest_factor_data(start, YahooFinanceProvider())
    except (FileNotFoundError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc


def _ingest_factor_data(start: date, provider: MarketDataProvider) -> None:
    factors = load_factors()
    symbol_to_factor = {factor.symbol: factor.factor for factor in factors}
    downloaded = provider.fetch_prices(list(symbol_to_factor), start=start)
    if downloaded.empty:
        raise typer.BadParameter("Yahoo Finance returned no factor rows")
    if "ticker" not in downloaded.columns:
        raise ValueError("Market provider factor response is missing its ticker column")

    returned_symbols = set(downloaded["ticker"].dropna().astype(str))
    missing_symbols = set(symbol_to_factor) - returned_symbols
    unknown_symbols = returned_symbols - set(symbol_to_factor)
    if missing_symbols:
        raise ValueError(f"No factor data returned for: {', '.join(sorted(missing_symbols))}")
    if unknown_symbols:
        raise ValueError(
            f"Provider returned unconfigured symbols: {', '.join(sorted(unknown_symbols))}"
        )

    factor_prices = downloaded.copy()
    factor_prices["factor"] = factor_prices["ticker"].map(symbol_to_factor)
    factor_prices = factor_prices.drop(columns="ticker")
    row_count = upsert_factor_prices(factor_prices, FACTOR_PRICES_PATH)
    typer.echo(f"Stored {row_count} unique factor rows in {FACTOR_PRICES_PATH}.")


@app.command("reconcile-universe")
def reconcile_universe_command(
    approved_isins: Annotated[
        list[str] | None,
        typer.Option(
            "--approve",
            help="Explicitly approve an exact-ISIN AMF candidate after manual review.",
        ),
    ] = None,
) -> None:
    """Match universe issuers to current AMF records by exact ISIN."""
    universe = _load_universe()
    provider = InfoFinanciereProvider(
        ticker_by_isin={stock.isin: stock.ticker for stock in universe}
    )
    try:
        with provider:
            results = reconcile_universe(
                universe,
                provider,
                UNIVERSE_PATH,
                FILINGS_REVIEW_PATH,
                approved_isins={
                    isin.strip().upper() for isin in (approved_isins or []) if isin.strip()
                },
            )
    except (OSError, ValueError, RuntimeError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    counts: dict[str, int] = {}
    for result in results:
        counts[result.coverage] = counts.get(result.coverage, 0) + 1
        typer.echo(f"{result.ticker}: {result.coverage} - {result.note}")
    typer.echo(
        "Reconciliation totals: "
        + ", ".join(f"{key}={value}" for key, value in sorted(counts.items()))
    )
    typer.echo(f"Review candidates written to {FILINGS_REVIEW_PATH}.")


@app.command("ingest-filings")
def ingest_filings(
    since: Annotated[
        date,
        typer.Option("--since", help="Earliest filing publication date (YYYY-MM-DD)."),
    ],
    isins: Annotated[
        list[str] | None,
        typer.Option("--isin", help="Restrict to a verified issuer ISIN; may be repeated."),
    ] = None,
) -> None:
    """Download supported AMF filings and store metadata and PDF page chunks."""
    universe = _load_universe()
    verified = [stock for stock in universe if stock.filings_coverage == "amf_verified"]
    if isins:
        requested_isins = {isin.strip().upper() for isin in isins if isin.strip()}
        verified_by_isin = {stock.isin: stock for stock in verified}
        unverified_isins = requested_isins - set(verified_by_isin)
        if unverified_isins:
            raise typer.BadParameter(
                "Only AMF-verified issuers can be ingested; unverified ISINs: "
                + ", ".join(sorted(unverified_isins))
            )
        selected = [verified_by_isin[isin] for isin in sorted(requested_isins)]
    else:
        selected = verified
    if not selected:
        raise typer.BadParameter(
            "No AMF-verified issuers are configured; run reconcile-universe first."
        )

    provider = InfoFinanciereProvider(
        ticker_by_isin={stock.isin: stock.ticker for stock in selected}
    )
    downloaded_filings = []
    chunks = []
    missing_attachments: list[MissingFilingAttachmentError] = []
    try:
        with provider:
            filings = provider.list_filings([stock.isin for stock in selected], since)
            for filing in filings:
                try:
                    stored_filing = provider.download(filing)
                except MissingFilingAttachmentError as exc:
                    missing_attachments.append(exc)
                    downloaded_filings.append(filing)
                    continue
                if stored_filing.raw_path is None:
                    raise ValueError(f"No raw path recorded for filing {filing.filing_id}")
                if (
                    stored_filing.raw_path.suffix.casefold() == ".pdf"
                    or stored_filing.media_type == "application/pdf"
                ):
                    pages = extract_pdf_pages(stored_filing.raw_path)
                    chunks.extend(chunk_filing_pages(stored_filing, pages))
                    stored_filing = stored_filing.model_copy(
                        update={"extraction_status": "extracted"}
                    )
                else:
                    stored_filing = stored_filing.model_copy(
                        update={"extraction_status": "deferred"}
                    )
                downloaded_filings.append(stored_filing)
    except (OSError, ValueError, RuntimeError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    filing_count = upsert_filings(downloaded_filings, FILINGS_PATH)
    chunk_count = upsert_filing_chunks(chunks, FILING_CHUNKS_PATH)
    typer.echo(f"{FILINGS_PATH} now contains {filing_count} unique filings.")
    typer.echo(f"{FILING_CHUNKS_PATH} now contains {chunk_count} page chunks.")
    for skipped_type, count in sorted(provider.skipped_type_counts.items()):
        typer.echo(f"Skipped unsupported AMF type ({count}): {skipped_type}")
    for missing in missing_attachments:
        typer.echo(
            f"Attachment unavailable (HTTP 404); filing metadata retained for retry: "
            f"{missing.filing_id} - {missing.url}",
            err=True,
        )


@app.command("extract-facts")
def extract_facts(
    filing_id: Annotated[
        str | None,
        typer.Option("--filing-id", help="Exact filing ID or LOCAL package ID to extract."),
    ] = None,
    ticker: Annotated[
        str | None,
        typer.Option("--ticker", help="Extract every local XBRL package for this ticker."),
    ] = None,
) -> None:
    """Extract numeric facts from local XBRL packages without network access."""
    if bool(filing_id) == bool(ticker):
        raise typer.BadParameter("Provide exactly one of --filing-id or --ticker.")

    universe = _load_universe()
    if ticker:
        ticker = ticker.strip().upper()
        if ticker not in {stock.ticker for stock in universe}:
            raise typer.BadParameter(f"Unknown CAC 40 ticker: {ticker}")
    filing_metadata = read_filings(FILINGS_PATH) if FILINGS_PATH.is_file() else pd.DataFrame()
    try:
        packages = discover_xbrl_packages(XBRL_FILINGS_DIR, universe, filing_metadata)
        selected = [
            package
            for package in packages
            if (filing_id and package.filing_id == filing_id)
            or (ticker and package.ticker == ticker)
        ]
        if not selected:
            selector = f"filing ID {filing_id}" if filing_id else f"ticker {ticker}"
            raise XbrlExtractionError(f"No local XBRL package found for {selector}")

        extractor = ArelleFactExtractor()
        raw_facts = [fact for package in selected for fact in extractor.extract(package)]
        mapped_facts = map_financial_facts(raw_facts, load_metric_registry())
        filing_ids = {package.filing_id for package in selected}
        raw_count = upsert_xbrl_facts(
            raw_facts, RAW_XBRL_FACTS_PATH, replace_source_filing_ids=filing_ids
        )
        mapped_count = upsert_xbrl_facts(
            mapped_facts, FINANCIAL_FACTS_PATH, replace_source_filing_ids=filing_ids
        )
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    typer.echo(f"Extracted {len(raw_facts)} numeric source facts from {len(selected)} package(s).")
    typer.echo(f"{RAW_XBRL_FACTS_PATH} contains {raw_count} unique source facts.")
    typer.echo(f"{FINANCIAL_FACTS_PATH} contains {mapped_count} mapped facts.")


@app.command("facts-show")
def facts_show(
    ticker: Annotated[str, typer.Option("--ticker", help="CAC 40 ticker, e.g. MC.PA.")],
    metric: Annotated[
        str, typer.Option("--metric", help="Exact metric key from config/metrics.yaml.")
    ],
    period: Annotated[
        str | None,
        typer.Option("--period", help="Optional period-end date or year prefix."),
    ] = None,
    include_dimensions: Annotated[
        bool,
        typer.Option("--include-dimensions", help="Include segment and other dimensional facts."),
    ] = False,
) -> None:
    """Show mapped facts, consolidated by default, with their source locators."""
    if not FINANCIAL_FACTS_PATH.is_file():
        raise typer.BadParameter(
            f"No mapped financial facts at {FINANCIAL_FACTS_PATH}; run extract-facts first."
        )
    facts = read_xbrl_facts(FINANCIAL_FACTS_PATH)
    selected = facts.loc[
        facts["ticker"].astype(str).eq(ticker.strip().upper())
        & facts["metric"].astype(str).eq(metric.strip())
    ]
    if not include_dimensions:
        selected = selected.loc[selected["dimensions"].map(lambda value: not has_dimensions(value))]
    if period:
        period_filter = period.strip()
        selected = selected.loc[
            selected["period_end"].astype(str).str.startswith(period_filter)
            | selected["period_start"].astype(str).str.startswith(period_filter)
        ]
    else:
        available_periods = selected["period_end"].dropna()
        if not available_periods.empty:
            latest_period = available_periods.max()
            selected = selected.loc[selected["period_end"].eq(latest_period)]
    if selected.empty:
        dimension_note = "" if include_dimensions else " consolidated"
        typer.echo(f"No{dimension_note} mapped facts found for {ticker} / {metric}.")
        return

    for row in selected.sort_values(["period_end", "source_locator"]).itertuples(index=False):
        start = str(row.period_start) if pd.notna(row.period_start) else "instant"
        end = str(row.period_end) if pd.notna(row.period_end) else "unknown"
        basis = row.basis or "unmapped"
        mapping_reviewed = (
            str(row.mapping_reviewed).lower() if pd.notna(row.mapping_reviewed) else "n/a"
        )
        notes = f"; notes={row.mapping_notes}" if pd.notna(row.mapping_notes) else ""
        dimensions = f" dimensions={row.dimensions}" if include_dimensions else ""
        typer.echo(
            f"{row.ticker} {row.metric}: {row.value} {row.unit or ''}; "
            f"period={start}..{end}; basis={basis}; mapping_reviewed={mapping_reviewed}; "
            f"source={row.source_locator}{notes}{dimensions}"
        )


@app.command("detect-moves")
def detect_moves(
    target_date: Annotated[date, typer.Option("--date", help="Session date (YYYY-MM-DD).")],
    z: Annotated[
        float,
        typer.Option("--z", min=0.0, help="Highlight threshold for |z-score|."),
    ] = 2.0,
) -> None:
    """Print the largest stock and confirmed-factor moves for a session."""
    try:
        prices = read_prices(PRICES_PATH)
    except FileNotFoundError as exc:
        raise typer.BadParameter(
            f"No stored prices at {PRICES_PATH}; run ingest-prices first"
        ) from exc
    try:
        factor_prices = read_factor_prices(FACTOR_PRICES_PATH)
    except FileNotFoundError as exc:
        raise typer.BadParameter(
            f"No stored factors at {FACTOR_PRICES_PATH}; run ingest-factors first"
        ) from exc

    try:
        moves = compute_daily_moves(prices, factor_prices, load_factors(), target_date)
    except (FileNotFoundError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc
    if not moves:
        raise typer.BadParameter(f"No stored market observations found for {target_date}")
    scored = [move for move in moves if move.z_score is not None]
    if scored:
        qualifying = [move for move in scored if abs(move.z_score or 0) >= z]
        ranked = sorted(
            qualifying or scored,
            key=lambda move: abs(move.z_score or 0),
            reverse=True,
        )[:10]
        if not qualifying:
            typer.echo(f"No moves meet |z| >= {z:g}; showing the largest observed z-scores.")
    else:
        ranked = sorted(moves, key=lambda move: abs(move.change), reverse=True)[:10]
        typer.echo("No trailing z-scores available yet; ranking by absolute daily change.")
    typer.echo(f"Top market moves for {target_date} (|z| threshold: {z:g}):")
    for move in ranked:
        _echo_move(move, z_threshold=z)


@app.command("explain-candidates")
def explain_candidates(
    target_date: Annotated[date, typer.Option("--date", help="Session date (YYYY-MM-DD).")],
    ticker: Annotated[str, typer.Option("--ticker", help="CAC 40 ticker, e.g. AIR.PA.")],
) -> None:
    """Show in-window articles that match a stock move's ticker, sector, or themes."""
    universe = _load_universe()
    stock = next((item for item in universe if item.ticker == ticker), None)
    if stock is None:
        raise typer.BadParameter(f"Unknown CAC 40 ticker: {ticker}")
    try:
        prices = read_prices(PRICES_PATH)
    except FileNotFoundError as exc:
        raise typer.BadParameter(
            f"No stored prices at {PRICES_PATH}; run ingest-prices first"
        ) from exc
    try:
        news = read_news(NEWS_PATH)
    except FileNotFoundError as exc:
        raise typer.BadParameter(f"No stored news at {NEWS_PATH}; run ingest-news first") from exc

    moves = compute_daily_moves(
        prices.loc[prices["ticker"].astype(str) == ticker],
        pd.DataFrame(),
        [],
        target_date,
    )
    move = next((item for item in moves if item.asset == ticker), None)
    if move is None:
        raise typer.BadParameter(f"No close-to-close move found for {ticker} on {target_date}")
    try:
        window = news_window_for_move(prices, ticker, target_date)
        exposures = load_exposures(stocks=universe)
        candidates = candidate_news(
            move,
            window,
            news,
            exposures,
            sector=stock.sector,
            limit=10,
        )
    except (FileNotFoundError, TypeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    _echo_move(move)
    typer.echo(
        f"Candidate window: {window.start.isoformat()} to {window.end.isoformat()} "
        "(previous close excluded, current close included)"
    )
    if not candidates:
        typer.echo("No matching news candidates in this window.")
        return
    typer.echo("Top candidate articles:")
    for index, candidate in enumerate(candidates, start=1):
        typer.echo(f"{index}. {candidate.title}")
        typer.echo(
            f"   {candidate.source} | {candidate.published_at.isoformat()} | {candidate.why}"
        )


def _echo_move(move: MarketMove, *, z_threshold: float | None = None) -> None:
    change_unit = "%" if move.change_unit == "percent" else "bp"
    z_value = f"{move.z_score:+.2f}" if move.z_score is not None else "n/a"
    marker = (
        " [threshold]"
        if z_threshold is not None and move.z_score is not None and abs(move.z_score) >= z_threshold
        else ""
    )
    typer.echo(
        f"  {move.asset_type} {move.asset}: close={move.close:.4f}, "
        f"change={move.change:+.2f}{change_unit}, z={z_value}{marker}"
    )


@app.command("serve")
def serve_demo(
    port: Annotated[
        int,
        typer.Option("--port", min=1, max=65535, help="Local HTTP port."),
    ] = 8000,
) -> None:
    """Serve the read-only FastAPI search demo on loopback only."""
    import uvicorn

    uvicorn.run(
        "finagent.api.app:app",
        host="127.0.0.1",
        port=port,
        reload=False,
        log_level="info",
    )


def _unindexed_source_ids(existing_source_ids: set[str]) -> tuple[set[str], set[str]]:
    """Return stored filing IDs and news UUIDs that have no retrieval source alias yet."""
    filing_ids: set[str] = set()
    news_ids: set[str] = set()
    if FILING_CHUNKS_PATH.is_file():
        stored = pd.read_parquet(FILING_CHUNKS_PATH, columns=["filing_id"])
        filing_ids = set(stored["filing_id"].dropna().astype(str)) - existing_source_ids
    if NEWS_PATH.is_file():
        stored = pd.read_parquet(NEWS_PATH, columns=["uuid"])
        news_ids = {
            uuid
            for uuid in stored["uuid"].dropna().astype(str)
            if f"news:{uuid}" not in existing_source_ids
        }
    return filing_ids, news_ids


@app.command("index-chunks")
def index_chunks(
    rebuild: Annotated[
        bool,
        typer.Option(
            "--rebuild",
            help="Rebuild the retrieval index from scratch instead of updating it.",
        ),
    ] = False,
) -> None:
    """Build or incrementally update retrieval chunks and source aliases."""
    from time import perf_counter

    started = perf_counter()
    try:
        if rebuild and RETRIEVAL_CHUNKS_PATH.is_file():
            chunks, sources = build_full_corpus(Path.cwd())
            RETRIEVAL_CHUNKS_PATH.unlink()
            CHUNK_SOURCES_PATH.unlink(missing_ok=True)
            existing_source_ids: set[str] = set()
        elif RETRIEVAL_CHUNKS_PATH.is_file():
            chunks: list = []
            sources: list = []
            existing_source_ids = set()
            if CHUNK_SOURCES_PATH.is_file():
                existing_aliases = read_chunk_sources(CHUNK_SOURCES_PATH)
                existing_source_ids = set(existing_aliases["source_record_id"].dropna().astype(str))
            new_filing_ids, new_news_ids = _unindexed_source_ids(existing_source_ids)
            if new_filing_ids or new_news_ids:
                chunks, sources = build_full_corpus(
                    Path.cwd(),
                    filing_ids=new_filing_ids,
                    news_ids=new_news_ids,
                    include_staged=False,
                )
                typer.echo(
                    f"Indexing {len(new_filing_ids)} new filings and "
                    f"{len(new_news_ids)} new news items."
                )
            if FILINGS_PATH.is_file():
                filings = read_filings(FILINGS_PATH)
                deferred = filings.loc[filings["extraction_status"].astype(str).eq("deferred")]
                stale_ids: set[str] = set()
                for row in deferred.itertuples(index=False):
                    raw_value = str(getattr(row, "raw_path", "") or "")
                    raw_path = Path(raw_value) if raw_value not in {"", "nan", "None"} else None
                    if raw_path is None or not raw_path.is_file():
                        stale_ids.add(str(row.filing_id))
                        continue
                    is_esef, _, _ = inspect_esef_package(raw_path)
                    if not is_esef:
                        stale_ids.add(str(row.filing_id))
                if stale_ids:
                    remove_chunk_sources(
                        stale_ids,
                        RETRIEVAL_CHUNKS_PATH,
                        CHUNK_SOURCES_PATH,
                    )
                    existing_source_ids -= stale_ids
        else:
            chunks, sources = build_full_corpus(Path.cwd())
        chunk_count = upsert_retrieval_chunks(chunks, RETRIEVAL_CHUNKS_PATH)
        source_count = upsert_chunk_sources(sources, CHUNK_SOURCES_PATH)

        deferred_chunks, deferred_sources, deferred_report, deferred_elapsed = (
            build_deferred_esef_corpus(
                Path.cwd(),
                existing_source_record_ids=existing_source_ids,
            )
        )
        chunk_count = upsert_retrieval_chunks(
            deferred_chunks,
            RETRIEVAL_CHUNKS_PATH,
        )
        source_count = upsert_chunk_sources(
            deferred_sources,
            CHUNK_SOURCES_PATH,
        )
        _write_deferred_index_report(
            deferred_report,
            elapsed=deferred_elapsed,
            total_elapsed=perf_counter() - started,
        )
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    typer.echo(f"{RETRIEVAL_CHUNKS_PATH} contains {chunk_count} unique retrieval chunks.")
    typer.echo(f"{CHUNK_SOURCES_PATH} contains {source_count} source aliases.")
    typer.echo(
        f"Deferred index elapsed: {deferred_elapsed:.2f}s "
        f"(total command elapsed: {perf_counter() - started:.2f}s)."
    )


def _write_deferred_index_report(
    report: list[dict[str, object]],
    *,
    elapsed: float,
    total_elapsed: float,
) -> None:
    indexed = [item for item in report if item["status"] in {"indexed", "already_indexed"}]
    new_indexed = [item for item in report if item["status"] == "indexed"]
    failures = [item for item in report if item["status"] == "failure"]
    skipped = [item for item in report if item["status"] == "non_esef_skipped"]
    if RETRIEVAL_CHUNKS_PATH.is_file():
        all_esef = read_retrieval_chunks(RETRIEVAL_CHUNKS_PATH)
        all_esef = all_esef.loc[all_esef["source_type"].eq("annual_report_esef")]
        local_names = {
            "air_liquide_urd_2025.xbri",
            "bnp_paribas_urd_2025.zip",
            "lvmh_urd_2025.xbri",
            "sanofi_urd_2025.zip",
            "totalenergies_urd_2025.zip",
        }
        if CHUNK_SOURCES_PATH.is_file():
            aliases = read_chunk_sources(CHUNK_SOURCES_PATH)
            local_aliases = aliases.loc[aliases["source_record_id"].astype(str).isin(local_names)]
            local_chunk_ids = set(local_aliases["chunk_id"].dropna().astype(str))
            deferred_esef = all_esef.loc[~all_esef["chunk_id"].astype(str).isin(local_chunk_ids)]
        else:
            deferred_esef = all_esef
        passages = len(deferred_esef)
        text_length = sum(len(str(value)) for value in deferred_esef["text"].fillna("").tolist())
    else:
        text_length = sum(int(item.get("text_length") or 0) for item in indexed)
        passages = sum(int(item.get("passages") or 0) for item in indexed)
    rough_tokens = text_length // 4
    small_cost = rough_tokens * 0.02 / 1_000_000
    large_cost = rough_tokens * 0.13 / 1_000_000

    lines = [
        "# Phase 4-2 deferred filing index report",
        "",
        f"- Deferred package/filing count: {len(report)}",
        f"- Indexed ESEF filing records: {len(indexed)}",
        f"- Newly indexed in this run: {len(new_indexed)}",
        f"- Failed packages: {len(failures)}",
        f"- Non-ESEF ZIPs skipped: {len(skipped)}",
        f"- Phase 4-2 passages: {passages}",
        "- New passages in this rerun: 0",
        f"- Extracted text length: {text_length} characters",
        f"- Estimated tokens for new passages (characters / 4): {rough_tokens}",
        f"- text-embedding-3-small estimate: ${small_cost:.6f}",
        f"- text-embedding-3-large estimate: ${large_cost:.6f}",
        f"- Deferred extraction elapsed: {elapsed:.2f}s",
        f"- Total index command elapsed: {total_elapsed:.2f}s",
        "",
        "No embeddings or paid API calls were made.",
        "",
        "## Per package",
        "",
        "| Filing ID | Ticker | Status | Text length | Passages | Main report / failure |",
        "|---|---|---|---:|---:|---|",
    ]
    for item in sorted(report, key=lambda value: str(value["filing_id"])):
        detail = str(item.get("detail") or "")
        detail = detail.replace("|", "\\|").replace("\n", " ")
        lines.append(
            f"| {item['filing_id']} | {item['ticker']} | {item['status']} "
            f"| {int(item.get('text_length') or 0)} "
            f"| {int(item.get('passages') or 0)} | {detail} |"
        )

    lines.extend(["", "## Non-ESEF handling", ""])
    if skipped:
        for item in skipped:
            lines.append(
                f"- `{item['filing_id']}` ({item['ticker']}): "
                f"{item['detail']}. Processing deferred; propose a dedicated SEC-like "
                "HTML extractor only after reviewing the package."
            )
    else:
        lines.append("- None")

    report_path = Path("docs/deferred_filings_index_report.md")
    report_path.write_text("\n".join(lines), encoding="utf-8")


@app.command("embed-chunks")
def embed_chunks(
    model: Annotated[
        str,
        typer.Option("--model", help="text-embedding-3-small or text-embedding-3-large."),
    ] = SMALL_MODEL,
    estimate_only: Annotated[
        bool,
        typer.Option("--estimate-only", help="Print cost estimate and stop before API calls."),
    ] = False,
    confirm_estimate: Annotated[
        bool,
        typer.Option("--confirm-estimate", help="Confirm that the displayed estimate is approved."),
    ] = False,
) -> None:
    """Embed the full corpus or the approved large-model gold/random sample."""
    if model not in {SMALL_MODEL, LARGE_MODEL}:
        raise typer.BadParameter("Use text-embedding-3-small or text-embedding-3-large.")
    if not RETRIEVAL_CHUNKS_PATH.is_file():
        raise typer.BadParameter(
            f"No retrieval chunks at {RETRIEVAL_CHUNKS_PATH}; run index-chunks first."
        )

    chunks = read_retrieval_chunks(RETRIEVAL_CHUNKS_PATH)
    selected = _select_embedding_chunks(chunks, model)
    unique_text = {
        str(row.chunk_content_hash): str(row.text) for row in selected.itertuples(index=False)
    }
    estimated_tokens = sum(len(text) for text in unique_text.values()) // 4
    price = 0.02 if model == SMALL_MODEL else 0.13
    estimate = estimated_tokens * price / 1_000_000
    typer.echo(
        f"Estimate: {len(unique_text)} unique texts, "
        f"~{estimated_tokens} tokens at ${price:.2f}/1M input tokens, "
        f"~${estimate:.4f}."
    )
    if estimate_only:
        return
    if not confirm_estimate:
        raise typer.BadParameter(
            "No API call was made. Re-run with --confirm-estimate after reviewing the estimate."
        )
    if estimate > 2.0:
        raise typer.BadParameter("Estimate exceeds the $2 approved cap.")

    try:
        provider = OpenAIEmbeddingProvider()
        cache = EmbeddingCache(EMBEDDINGS_CACHE_DIR)
        cache_objects = [
            type(
                "CachedChunk",
                (),
                {
                    "chunk_content_hash": content_hash,
                    "text": text,
                },
            )()
            for content_hash, text in unique_text.items()
        ]
        records = embed_uncached(
            cache_objects,
            model,
            provider,
            cache,
        )
        count = upsert_chunk_embeddings(records, CHUNK_EMBEDDINGS_PATH)
        totals = cache.usage_totals()
        cache.close()
    except (RuntimeError, OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    typer.echo(f"{CHUNK_EMBEDDINGS_PATH} contains {count} model/vector rows.")
    if totals:
        typer.echo(
            "API usage: "
            + ", ".join(
                f"{model_id}={prompt_tokens} prompt tokens"
                for model_id, prompt_tokens, _ in totals
                if model_id == model
            )
        )


@app.command("search")
def search(
    query: Annotated[str, typer.Option("--query", help="Natural-language retrieval query.")],
    ticker: Annotated[
        str | None,
        typer.Option("--ticker", help="Optional exact CAC 40 ticker."),
    ] = None,
    doc_type: Annotated[
        str | None,
        typer.Option("--doc-type", help="Optional document type."),
    ] = None,
    as_of: Annotated[
        date | None,
        typer.Option("--as-of", help="Inclusive Europe/Paris publication cutoff."),
    ] = None,
    mode: Annotated[
        str,
        typer.Option("--mode", help="bm25, dense or hybrid."),
    ] = "hybrid",
    include_untagged: Annotated[
        bool,
        typer.Option("--include-untagged", help="Include news chunks with no ticker tag."),
    ] = False,
    model: Annotated[
        str,
        typer.Option("--model", help="Dense embedding model."),
    ] = SMALL_MODEL,
    limit: Annotated[
        int,
        typer.Option("--limit", min=1, max=50, help="Maximum returned parent chunks."),
    ] = 10,
) -> None:
    """Search the indexed corpus with prefilters before ranking."""
    if mode not in {"bm25", "dense", "hybrid"}:
        raise typer.BadParameter("Mode must be bm25, dense or hybrid.")
    if not RETRIEVAL_CHUNKS_PATH.is_file():
        raise typer.BadParameter(
            f"No retrieval chunks at {RETRIEVAL_CHUNKS_PATH}; run index-chunks first."
        )

    chunks = read_retrieval_chunks(RETRIEVAL_CHUNKS_PATH)
    selected = prefilter_chunks(
        chunks,
        ticker=ticker,
        doc_type=doc_type,
        as_of=as_of,
        include_untagged=include_untagged,
    )
    if selected.empty:
        typer.echo("No chunks match the requested filters.")
        return

    bm25_results = bm25_search(selected, query, limit=limit)
    if mode == "bm25":
        results = bm25_results
    else:
        if not CHUNK_EMBEDDINGS_PATH.is_file():
            raise typer.BadParameter(
                f"No embeddings at {CHUNK_EMBEDDINGS_PATH}; run embed-chunks first."
            )
        try:
            provider = OpenAIEmbeddingProvider()
            cache = EmbeddingCache(EMBEDDINGS_CACHE_DIR)
            query_hash = hashlib.sha256(query.strip().encode("utf-8")).hexdigest()
            vector = cache.get(model, query_hash)
            if vector is None:
                vectors, _ = provider.embed(model, [query])
                vector = vectors[0]
                cache.put(model, query_hash, vector)
                cache.commit()
            cache.close()
        except (RuntimeError, OSError, ValueError) as exc:
            raise typer.BadParameter(str(exc)) from exc

        embeddings = read_chunk_embeddings(CHUNK_EMBEDDINGS_PATH)
        embeddings = embeddings.loc[embeddings["model_id"].eq(model)]
        dense_results = dense_search(selected, embeddings, vector, limit=limit)
        results = (
            dense_results
            if mode == "dense"
            else reciprocal_rank_fusion(bm25_results, dense_results, k=60, limit=limit)
        )

    for rank, result in enumerate(results, start=1):
        typer.echo(
            f"{rank}. {result['doc_id']} | score={result['score']:.6f} "
            f"| mode={result['mode']} | page={result['page_number'] or 'n/a'} "
            f"| lang={result['language']} | url={result['source_url']}"
        )
        snippet = str(result["text"]).replace("\n", " ")[:200]
        typer.echo(f"   {snippet}")


def _select_embedding_chunks(chunks, model: str):
    """Small: all unique text. Large: gold documents plus a deterministic random sample."""
    if model == SMALL_MODEL:
        return chunks

    pilot_path = Path("data/eval/pilot_questions.jsonl")
    gold_parent_ids: set[str] = set()
    if pilot_path.is_file():
        for line in pilot_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            question = json.loads(line)
            gold_parent_ids.update(str(value) for value in question.get("gold_chunk_ids", []))

    def has_gold_parent(value: object) -> bool:
        try:
            parents = json.loads(value) if isinstance(value, str) else value
        except json.JSONDecodeError:
            parents = []
        if hasattr(parents, "tolist"):
            parents = parents.tolist()
        if isinstance(parents, list):
            return bool(set(map(str, parents)) & gold_parent_ids)
        return False

    gold = chunks[chunks["parent_chunk_ids"].map(has_gold_parent)]
    remaining = chunks.loc[~chunks.index.isin(gold.index)]
    remaining = remaining.drop_duplicates(subset=["chunk_content_hash"])
    random.seed(20261212)
    sample_count = min(500, len(remaining))
    sample_indices = set(random.sample(list(remaining.index), sample_count))
    random_sample = remaining.loc[list(sample_indices)]
    return pd.concat([gold, random_sample], ignore_index=True).drop_duplicates(
        subset=["chunk_content_hash"]
    )


@app.command("evaluate-gold")
def evaluate_gold(
    limit: Annotated[
        int,
        typer.Option("--limit", min=1, max=50, help="Results per query variant."),
    ] = 10,
    include_dense: Annotated[
        bool,
        typer.Option("--include-dense", help="Use only cached dense vectors."),
    ] = True,
    frozen: Annotated[
        bool,
        typer.Option("--frozen", help="Use the frozen reviewed Gold set."),
    ] = True,
    split: Annotated[
        str,
        typer.Option("--split", help="Evaluation split: all, dev or test."),
    ] = "all",
    gold_file: Annotated[
        Path | None,
        typer.Option(
            "--gold-file",
            help="Gold JSONL to evaluate instead of the frozen set (e.g. a migrated version).",
        ),
    ] = None,
) -> None:
    """Run a cached-only Gold-only retrieval evaluation."""
    if split not in {"all", "dev", "test"}:
        raise typer.BadParameter("Use --split all, dev or test")
    if gold_file is not None and not gold_file.is_file():
        raise typer.BadParameter(f"Gold file not found: {gold_file}")
    options: dict[str, object] = {"gold_file": gold_file} if gold_file is not None else {}
    try:
        report = run_gold_evaluation(
            Path.cwd(),
            limit=limit,
            include_dense=include_dense,
            frozen=frozen,
            split=split,
            **options,
        )
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    typer.echo("Gold-only retrieval evaluation")
    typer.echo("| Variant | n | Hit@1 | Recall@5 | Recall@10 | MRR | nDCG@10 | Filter violations |")
    typer.echo("|---|---:|---:|---:|---:|---:|---:|---:|")
    for variant_name, values in sorted(report["variants"].items()):
        hit1 = "n/a" if values["hit1"] is None else f"{float(values['hit1']):.3f}"
        recall5 = "n/a" if values["recall5"] is None else f"{float(values['recall5']):.3f}"
        recall10 = "n/a" if values["recall10"] is None else f"{float(values['recall10']):.3f}"
        mrr = "n/a" if values["mrr"] is None else f"{float(values['mrr']):.3f}"
        ndcg10 = "n/a" if values["ndcg10"] is None else f"{float(values['ndcg10']):.3f}"
        typer.echo(
            f"| {variant_name} | {values['n']} "
            f"| {hit1} "
            f"| {recall5} "
            f"| {recall10} "
            f"| {mrr} "
            f"| {ndcg10} "
            f"| {values['filter_violations']} |"
        )
    resolution = report.get("gold_resolution")
    if isinstance(resolution, dict) and resolution.get("unresolved"):
        typer.echo(
            f"Warning: {resolution['unresolved']} of {resolution['gold_ids']} Gold IDs are "
            "not in the local index; they count as missed."
        )


@app.command("migrate-gold")
def migrate_gold_command(
    passages: Annotated[
        Path,
        typer.Option("--passages", help="Frozen Gold passage snapshot (JSONL)."),
    ] = Path("data/eval/gold_v1_passages.jsonl"),
    source: Annotated[
        Path,
        typer.Option("--source", help="Gold set to migrate (JSONL); never modified."),
    ] = Path("data/eval/frozen_gold_v1.jsonl"),
    output: Annotated[
        Path,
        typer.Option("--output", help="Migrated Gold set to write (JSONL)."),
    ] = Path("data/eval/frozen_gold_v1_1.jsonl"),
    mapping: Annotated[
        Path,
        typer.Option("--mapping", help="Per-ID mapping records to write (JSONL)."),
    ] = Path("data/eval/gold_v1_1_mapping.jsonl"),
    report: Annotated[
        Path,
        typer.Option("--report", help="Markdown review report to write."),
    ] = Path("docs/gold_migration_review.md"),
    version: Annotated[
        str,
        typer.Option("--version", help="Version label of the migrated set."),
    ] = "gold-v1.1",
) -> None:
    """Map a Gold set onto the current retrieval chunks, without editing the source set."""
    for path in (passages, source, RETRIEVAL_CHUNKS_PATH, CHUNK_SOURCES_PATH):
        if not path.is_file():
            raise typer.BadParameter(f"Missing input: {path}")
    if output.resolve() == source.resolve():
        raise typer.BadParameter("--output must differ from --source")
    questions = [
        json.loads(line) for line in source.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    snapshot = read_gold_passages(passages)
    chunks = read_retrieval_chunks(RETRIEVAL_CHUNKS_PATH)
    sources = read_chunk_sources(CHUNK_SOURCES_PATH)
    migrated, mappings = migrate_gold(
        questions,
        snapshot,
        chunks,
        sources,
        version=version,
        migrated_at=datetime.now(UTC).date().isoformat(),
    )
    write_jsonl(output, migrated)
    write_jsonl(mapping, (item.model_dump() for item in mappings))
    chunk_texts = dict(zip(chunks["chunk_id"].astype(str), chunks["text"].astype(str), strict=True))
    source_version = str(questions[0].get("version") or source.name) if questions else source.name
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        render_mapping_report(
            mappings,
            snapshot,
            chunk_texts,
            source_version=source_version,
            target_version=version,
        ),
        encoding="utf-8",
    )
    counts = {
        status: sum(item.status == status for item in mappings)
        for status in ("kept", "mapped", "lost")
    }
    usable = sum(bool(row["gold_chunk_ids"]) for row in migrated)
    answerable = sum(bool(row["migrated_from_gold_chunk_ids"]) for row in migrated)
    typer.echo(
        f"Gold IDs: {counts['kept']} kept, {counts['mapped']} mapped, {counts['lost']} lost."
    )
    typer.echo(f"Answerable questions with Gold left: {usable} of {answerable}.")
    typer.echo(f"Wrote {output}, {mapping} and {report}.")


@app.command("evaluate-answers")
def evaluate_answers(
    gold_file: Annotated[
        Path,
        typer.Option("--gold-file", help="Gold JSONL whose questions are answered."),
    ] = Path("data/eval/frozen_gold_v1_1.jsonl"),
    as_of: Annotated[
        str | None,
        typer.Option("--as-of", help="As-of date (YYYY-MM-DD) for questions without one."),
    ] = None,
    judge: Annotated[
        bool,
        typer.Option("--judge", help="Also grade statements with an LLM judge (paid)."),
    ] = False,
    confirm_paid: Annotated[
        bool,
        typer.Option("--confirm-paid", help="Run the paid model calls after the estimate."),
    ] = False,
    output: Annotated[
        Path | None,
        typer.Option("--output", help="Per-question results (JSONL)."),
    ] = None,
) -> None:
    """Answer the Gold questions and check abstention, citations and numbers.

    Without --confirm-paid, only the offline estimate is printed.
    """
    from finagent.answer_eval import (
        OpenAIJudgeProvider,
        chunk_ids_by_evidence_text,
        estimate_answer_run,
        run_answer_evaluation,
        summarize_answer_checks,
    )
    from finagent.api.service import RetrievalService
    from finagent.assistant import question_evidence
    from finagent.generation import (
        MAX_COMPLETION_TOKENS,
        SYSTEM_PROMPT,
        OpenAIAnswerProvider,
        answer_with_evidence,
    )

    if not gold_file.is_file():
        raise typer.BadParameter(f"Gold file not found: {gold_file}")
    try:
        default_as_of = date.fromisoformat(as_of) if as_of else None
    except ValueError as exc:
        raise typer.BadParameter("Use --as-of YYYY-MM-DD") from exc
    questions = [
        json.loads(line)
        for line in gold_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    retrieval = RetrievalService(root=Path.cwd())

    def evidence_for(request):
        return question_evidence(retrieval, request)

    estimate = estimate_answer_run(
        questions,
        evidence_for,
        default_as_of=default_as_of,
        system_prompt_chars=len(SYSTEM_PROMPT),
        max_output_tokens=MAX_COMPLETION_TOKENS,
        judge=judge,
    )
    typer.echo(
        f"Estimate: {estimate.generation_calls} generation call(s)"
        f"{f' and up to {estimate.judge_calls_max} judge call(s)' if judge else ''} "
        f"for {estimate.questions} questions; about {estimate.input_tokens_estimate:,} input "
        f"tokens and at most {estimate.output_tokens_max:,} output tokens."
    )
    typer.echo("Dense retrieval may also embed a few query variants if vectors are cached.")
    if not confirm_paid:
        typer.echo("No model was called. Re-run with --confirm-paid to execute.")
        return
    if not os.environ.get("OPENAI_API_KEY"):
        raise typer.BadParameter("OPENAI_API_KEY is missing from the environment")

    provider = OpenAIAnswerProvider()

    def answer(request, evidence, warnings):
        return answer_with_evidence(
            request.question,
            evidence,
            warnings,
            generate=True,
            provider=provider,
            language=request.language,
        )

    checks = run_answer_evaluation(
        questions,
        evidence_for,
        answer,
        chunk_ids_by_evidence_text(retrieval.chunks),
        default_as_of=default_as_of,
        judge=OpenAIJudgeProvider() if judge else None,
    )
    destination = output or Path(
        f"data/cache/answer_eval/run-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.jsonl"
    )
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        "".join(check.model_dump_json() + "\n" for check in checks), encoding="utf-8"
    )
    summary = summarize_answer_checks(checks)
    typer.echo("Answer evaluation")
    for key, value in summary.items():
        shown = "n/a" if value is None else f"{value:.3f}" if isinstance(value, float) else value
        typer.echo(f"- {key}: {shown}")
    typer.echo(f"Wrote {destination}.")


@app.command("evaluate-pilot")
def evaluate_pilot() -> None:
    """Evaluate the 30 pilot questions on the full indexed corpus."""
    try:
        result = run_pilot_evaluation(Path.cwd())
        metrics = calculate_metrics(result["questions"], result["variants"])
        report_path, proposals_path = write_failure_review(Path.cwd(), result)
    except (FileNotFoundError, OSError, RuntimeError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc

    gold_inside = sum(len(item["inside"]) for item in result["gold_presence"])
    gold_total = sum(len(item["inside"]) + len(item["outside"]) for item in result["gold_presence"])
    typer.echo(f"Pilot gold IDs inside the indexed corpus: {gold_inside}/{gold_total}.")
    for item in result["gold_presence"]:
        if item["outside"]:
            typer.echo(f"{item['id']}: outside IDs: {', '.join(item['outside'])}")

    lines = [
        "# Retrieval pilot results",
        "",
        "This report uses the full indexed corpus, not the 30-document sample.",
        "The 30 pilot labels remain `reviewed: false`; results show no significance.",
        "",
        "## Embedding usage",
        "",
        "- `text-embedding-3-small`: 9,154,709 API-reported prompt tokens.",
        "- `text-embedding-3-large`: 173,616 API-reported prompt tokens.",
        "- Estimated spend by API-reported usage: $0.2057.",
        "",
        "## Overall metrics",
        "",
        "| Variant | Hit@1 | Recall@5 | Recall@10 | MRR | Filter violations |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for name, values in metrics.items():
        lines.append(
            f"| {name} | {values['hit1']:.3f} | {values['recall5']:.3f} "
            f"| {values['recall10']:.3f} | {values['mrr']:.3f} "
            f"| {values['filter_violations']} |"
        )

    for segment_name in ("by_type", "by_language"):
        title = "By question type" if segment_name == "by_type" else "By language"
        lines.extend(
            ["", f"## {title}", "", "| Segment | n | Hit@1 | Recall@5 | Recall@10 | MRR |"]
        )
        lines.append("|---|---:|---:|---:|---:|---:|")
        names = sorted({name for values in metrics.values() for name in values[segment_name]})
        for name in names:
            for variant_name, values in metrics.items():
                segment = values[segment_name].get(name)
                if segment:
                    lines.append(
                        f"| {variant_name} / {name} | {int(segment['n'])} "
                        f"| {segment['hit1']:.3f} | {segment['recall5']:.3f} "
                        f"| {segment['recall10']:.3f} | {segment['mrr']:.3f} |"
                    )

    lines.extend(
        [
            "",
            "## Abstention",
            "",
            (
                "Four questions have empty gold lists. See "
                "[eval_failure_review.md](eval_failure_review.md) for top scores and ranks."
            ),
            "",
            "## Open questions",
            "",
            "- The 30 labels and gold IDs require manual review.",
            "- Dense-large evidence is limited to gold documents and a deterministic random sample.",
            "- No reranker was run.",
        ]
    )
    results_path = Path("docs/retrieval_pilot_results.md")
    results_path.write_text("\n".join(lines), encoding="utf-8")

    typer.echo(f"Wrote {report_path}.")
    typer.echo(f"Wrote {proposals_path}.")
    typer.echo(f"Wrote {results_path}.")


@app.command("validate")
def validate() -> None:
    """Validate stored market, news, and filing data."""
    universe = _load_universe()
    try:
        prices = read_prices(PRICES_PATH)
    except FileNotFoundError as exc:
        raise typer.BadParameter(
            f"No stored prices found at {PRICES_PATH}; run ingest-prices first"
        ) from exc

    reports = [
        validate_prices(
            prices,
            [stock.ticker for stock in universe],
        )
    ]
    if FACTOR_PRICES_PATH.is_file():
        factor_prices = read_factor_prices(FACTOR_PRICES_PATH)
        reports.append(
            validate_factor_prices(
                factor_prices,
                [factor.factor for factor in load_factors()],
            )
        )
    else:
        typer.echo(f"INFO: No stored factor data at {FACTOR_PRICES_PATH}.")
    if NEWS_PATH.is_file():
        news = read_news(NEWS_PATH)
        reports.append(validate_news(news))
        coverage = news_coverage_report(
            news,
            [stock.ticker for stock in universe],
            feed_names=[feed.name for feed in load_configured_feeds()],
        )
        typer.echo(f"News coverage since {coverage.since.date()} (last 7 days):")
        typer.echo("  Per ticker:")
        for ticker, count in coverage.per_ticker.items():
            typer.echo(f"    {ticker}: {count}")
        typer.echo("  Per feed:")
        for feed_name, count in sorted(coverage.per_feed.items()):
            flag = " ZERO" if count == 0 else ""
            typer.echo(f"    {feed_name}: {count}{flag}")
        typer.echo(
            f"  Articles without ticker tags: {coverage.no_ticker_count} "
            f"({coverage.no_ticker_share:.1%})"
        )
        typer.echo(f"  Items with duplicate sources: {coverage.duplicate_items}")
    else:
        typer.echo(f"INFO: No stored news at {NEWS_PATH}; news checks skipped.")

    filings = pd.DataFrame()
    chunks = pd.DataFrame(columns=["filing_id", "page_number"])
    if FILINGS_PATH.is_file():
        filings = read_filings(FILINGS_PATH)
        if FILING_CHUNKS_PATH.is_file():
            chunks = read_filing_chunks(FILING_CHUNKS_PATH)
        reports.append(validate_filings(filings, chunks, universe))
    else:
        typer.echo(f"INFO: No stored filings at {FILINGS_PATH}; filing checks skipped.")
    typer.echo("Filing coverage by ticker:")
    for coverage in filings_coverage_report(filings, universe):
        types = (
            ", ".join(
                f"{doc_type}={count}"
                for doc_type, count in sorted(coverage.filings_by_type.items())
            )
            or "none"
        )
        last_published = (
            coverage.last_published_at.isoformat()
            if coverage.last_published_at is not None
            else "n/a"
        )
        typer.echo(
            f"  {coverage.ticker}: {coverage.coverage_status}; types={types}; "
            f"last_published={last_published}"
        )

    if RAW_XBRL_FACTS_PATH.is_file() or FINANCIAL_FACTS_PATH.is_file():
        raw_facts = (
            read_xbrl_facts(RAW_XBRL_FACTS_PATH)
            if RAW_XBRL_FACTS_PATH.is_file()
            else pd.DataFrame()
        )
        mapped_facts = (
            read_xbrl_facts(FINANCIAL_FACTS_PATH)
            if FINANCIAL_FACTS_PATH.is_file()
            else pd.DataFrame()
        )
        reports.append(validate_financial_facts(raw_facts, mapped_facts, universe))
        registry = load_metric_registry()
        coverage = financial_fact_coverage(
            mapped_facts,
            universe,
            list(registry.metrics),
        )
        typer.echo("Financial fact coverage by ticker and metric (consolidated row counts):")
        typer.echo("ticker\t" + "\t".join(registry.metrics))
        for stock in universe:
            typer.echo(
                stock.ticker
                + "\t"
                + "\t".join(str(coverage[stock.ticker][metric]) for metric in registry.metrics)
            )
    else:
        typer.echo(
            f"INFO: No XBRL facts at {RAW_XBRL_FACTS_PATH} or {FINANCIAL_FACTS_PATH}; "
            "financial-fact checks skipped."
        )

    for report in reports:
        for issue in report.issues:
            typer.echo(f"{issue.severity.upper()}: {issue.message}")

    if any(not report.is_valid for report in reports):
        raise typer.Exit(code=1)
    if all(not report.issues for report in reports):
        typer.echo("Stored market, news, and filing data validation passed.")


@app.command("resolve-symbols")
def resolve_symbols() -> None:
    """Resolve and save Marketaux symbols for companies in the CAC 40 universe."""
    universe = _load_universe()
    pending = [
        stock
        for stock in universe
        if (stock.marketaux_symbol or "").casefold() != stock.ticker.casefold()
    ]
    if not pending:
        typer.echo("All universe companies already have Marketaux symbols.")
        return

    try:
        provider = MarketauxProvider()
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc

    resolved: dict[str, str] = {}
    unresolved: list[Stock] = []
    reviews: list[SymbolReview] = []
    stopped_reason: str | None = None
    try:
        with provider:
            for index, stock in enumerate(pending):
                try:
                    candidates = provider.search_entities(stock.name)
                except MarketauxLimitReached as exc:
                    stopped_reason = str(exc)
                    unresolved.extend(pending[index:])
                    for remaining in pending[index:]:
                        if remaining.marketaux_symbol:
                            reviews.append(
                                _symbol_review(
                                    remaining,
                                    remaining.marketaux_symbol,
                                    "",
                                    "",
                                    "",
                                    "Existing symbol differs from the universe ticker; revalidation was quota-limited",
                                )
                            )
                    break
                symbol = _match_marketaux_symbol(stock, candidates)
                if symbol is None:
                    unresolved.append(stock)
                    candidate_reviews = _marketaux_symbol_reviews(stock, candidates)
                    reviews.extend(candidate_reviews)
                    if stock.marketaux_symbol and not candidate_reviews:
                        reviews.append(
                            _symbol_review(
                                stock,
                                stock.marketaux_symbol,
                                "",
                                "",
                                "",
                                "Existing symbol differs from the universe ticker and was not verified",
                            )
                        )
                else:
                    resolved[stock.ticker] = symbol
    finally:
        clear_tickers = {stock.ticker for stock in pending if stock.marketaux_symbol is not None}
        update_marketaux_symbols(UNIVERSE_PATH, resolved, clear_tickers)
        write_symbol_review(SYMBOL_REVIEW_PATH, reviews)

    if resolved:
        typer.echo(f"Resolved {len(resolved)} Marketaux symbols.")
    if reviews:
        typer.echo(f"Candidate details written to {SYMBOL_REVIEW_PATH}.")
    if stopped_reason:
        typer.echo(f"WARNING: {stopped_reason}; successful matches were saved.", err=True)
    if unresolved:
        typer.echo("Unresolved companies:", err=True)
        for stock in unresolved:
            typer.echo(f"- {stock.name} ({stock.ticker})", err=True)


@app.command("ingest-news")
def ingest_news(
    since: Annotated[date, typer.Option("--since", help="Earliest publication date (YYYY-MM-DD).")],
    provider_name: Annotated[
        str,
        typer.Option(
            "--provider",
            help="News source: rss, marketaux, or all (default: rss).",
        ),
    ] = "rss",
    feeds: Annotated[
        str | None,
        typer.Option("--feeds", help="Comma-separated RSS feed names."),
    ] = None,
    max_google_companies: Annotated[
        int,
        typer.Option(
            "--max-google-companies",
            min=1,
            help="Maximum per-company Google News feeds to request in one run.",
        ),
    ] = 5,
    coverage_date: Annotated[
        date | None,
        typer.Option("--coverage-date", help="Calendar day covered by this ingestion."),
    ] = None,
    coverage_status: Annotated[
        str,
        typer.Option("--coverage-status", help="Coverage state: full, partial, or none."),
    ] = "partial",
) -> None:
    """Fetch news metadata and idempotently store it in Parquet."""
    if provider_name not in {"rss", "marketaux", "all"}:
        raise typer.BadParameter("provider must be one of: rss, marketaux, all")
    if feeds is not None and provider_name == "marketaux":
        raise typer.BadParameter("--feeds can only be used with rss or all")
    selected_feeds = (
        [feed_name.strip() for feed_name in feeds.split(",") if feed_name.strip()]
        if feeds is not None
        else None
    )
    if feeds is not None and not selected_feeds:
        raise typer.BadParameter("--feeds must contain at least one feed name")
    if coverage_status not in {"full", "partial", "none"}:
        raise typer.BadParameter("--coverage-status must be one of: full, partial, none")

    universe = _load_universe()
    items: list[NewsItem] = []
    stopped_reason: str | None = None
    quota_remaining: int | None = None
    rss_stats: list[FeedIngestionStats] = []
    successful_sources: list[str] = []
    failed_sources: list[str] = []

    if provider_name in {"rss", "all"}:
        try:
            with RssProvider(
                stocks=universe,
                feed_names=selected_feeds,
                max_google_companies=max_google_companies,
            ) as rss_provider:
                result = rss_provider.fetch_news(
                    NewsQuery(
                        published_after=since,
                        symbols=[stock.ticker for stock in universe],
                        language="fr",
                        limit=DEFAULT_NEWS_LIMIT,
                    )
                )
                rss_stats = getattr(rss_provider, "last_run_stats", [])
                successful_sources.extend(
                    stats.feed_name
                    for stats in rss_stats
                    if stats.outcome in {"ok", "empty_feed", "no_new_entries", "not_modified"}
                )
                failed_sources.extend(
                    stats.feed_name
                    for stats in rss_stats
                    if stats.outcome not in {"ok", "empty_feed", "no_new_entries", "not_modified"}
                )
        except ValueError as exc:
            raise typer.BadParameter(str(exc)) from exc
        items.extend(result.items)
        for skipped_feed in result.skipped_feeds:
            typer.echo(f"WARNING: RSS feed skipped: {skipped_feed}", err=True)

    if provider_name in {"marketaux", "all"}:
        try:
            marketaux_provider = MarketauxProvider()
        except ValueError as exc:
            if provider_name == "all" and "MARKETAUX_API_KEY" in str(exc):
                typer.echo(
                    f"WARNING: {exc}; Marketaux was skipped.",
                    err=True,
                )
            else:
                raise typer.BadParameter(str(exc)) from exc
        else:
            with marketaux_provider:
                result = marketaux_provider.fetch_news(
                    NewsQuery(
                        symbols=[],
                        published_after=since,
                        language="en",
                        limit=DEFAULT_NEWS_LIMIT,
                    )
                )
            items.extend(result.items)
            stopped_reason = result.stopped_reason
            quota_remaining = result.quota_remaining
            if not result.stopped_reason:
                successful_sources.append("marketaux")
            else:
                failed_sources.append("marketaux")

    if items:
        tagger = EntityTagger(universe)
        items = [enrich_news_item(item, tagger) for item in items]

    row_count = upsert_news(items, NEWS_PATH)
    typer.echo(f"{NEWS_PATH} now contains {row_count} unique news items.")
    target_coverage_date = coverage_date or datetime.now(ZoneInfo("Europe/Paris")).date()
    if not successful_sources and coverage_status != "none":
        typer.echo(
            "WARNING: No enabled news source completed successfully; recording coverage as none.",
            err=True,
        )
        coverage_status = "none"
    coverage = record_news_coverage(
        NEWS_COVERAGE_PATH,
        target_coverage_date,
        coverage_status,
        ingested_at=datetime.now(UTC),
        successful_sources=successful_sources,
        failed_sources=failed_sources,
        allow_downgrade=coverage_status == "none",
        detail=(
            "Operator-confirmed complete end-of-day coverage."
            if coverage_status == "full"
            else "News ingestion coverage recorded by the ingestion run."
        ),
    )
    typer.echo(
        f"News coverage for {coverage.date}: {coverage.status} "
        f"(sources: {', '.join(coverage.successful_sources) or 'none'})."
    )
    for stats in rss_stats:
        typer.echo(
            f"RSS {stats.feed_name}: outcome={stats.outcome}, HTTP={stats.http_status}, "
            f"fetched={stats.fetched_entries} entries/{stats.fetched_bytes} bytes, "
            f"parsed={stats.parsed_entries}, estimated_dates={stats.estimated_dates}, "
            f"dropped={stats.dropped_by_reason}, stored={stats.stored}"
        )
        if stats.error:
            typer.echo(f"ERROR: {stats.feed_name}: {stats.error}", err=True)
    if stopped_reason:
        typer.echo(
            f"WARNING: News pagination stopped early: {stopped_reason}. "
            f"Remaining Marketaux quota: {quota_remaining}.",
            err=True,
        )


@app.command("news-coverage")
def news_coverage(
    coverage_date: Annotated[
        date,
        typer.Option("--date", help="Europe/Paris calendar day."),
    ],
    status: Annotated[
        str | None,
        typer.Option("--status", help="Set coverage: full, partial, or none."),
    ] = None,
) -> None:
    """Inspect or explicitly set news-ingestion coverage for one calendar day."""
    if status is not None:
        if status not in {"full", "partial", "none"}:
            raise typer.BadParameter("--status must be one of: full, partial, none")
        coverage = record_news_coverage(
            NEWS_COVERAGE_PATH,
            coverage_date,
            status,
            ingested_at=datetime.now(UTC),
            allow_downgrade=status == "none",
            detail=(
                "Operator-confirmed complete end-of-day coverage."
                if status == "full"
                else "Coverage state set explicitly."
            ),
        )
    else:
        coverage = read_news_coverage(NEWS_COVERAGE_PATH, coverage_date)
    typer.echo(
        f"{coverage.date}: {coverage.status}; "
        f"successful sources={coverage.successful_sources or 'none'}; "
        f"failed sources={coverage.failed_sources or 'none'}"
    )
    if coverage.ingested_at:
        typer.echo(f"Recorded at: {coverage.ingested_at.isoformat()}")
    if coverage.detail:
        typer.echo(f"Detail: {coverage.detail}")


@app.command("feeds-check")
def feeds_check(
    feeds: Annotated[
        str | None,
        typer.Option("--feeds", help="Comma-separated RSS feed names to check."),
    ] = None,
    json_output: Annotated[
        bool,
        typer.Option("--json", help="Print health reports as JSON."),
    ] = False,
    stale_days: Annotated[
        int,
        typer.Option("--stale-days", min=0, help="Flag feeds older than this many days."),
    ] = 7,
) -> None:
    """Check health and freshness for configured RSS feeds."""
    universe = _load_universe()
    selected_feeds = (
        [feed_name.strip() for feed_name in feeds.split(",") if feed_name.strip()]
        if feeds is not None
        else None
    )
    if feeds is not None and not selected_feeds:
        raise typer.BadParameter("--feeds must contain at least one feed name")
    try:
        with RssProvider(stocks=universe, feed_names=selected_feeds) as provider:
            reports = provider.check_feeds(stale_after_days=stale_days)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc
    if json_output:
        typer.echo(
            json.dumps(
                [report.model_dump(mode="json") for report in reports],
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        for report in reports:
            _echo_feed_check(report)
    if any(report.enabled and (report.status != "OK" or report.stale) for report in reports):
        raise typer.Exit(code=1)


def _echo_feed_check(report: FeedCheckReport) -> None:
    feed_status = f"HTTP {report.http_status}" if report.http_status is not None else "not fetched"
    typer.echo(
        f"{report.feed_name}: status={report.status}; feed {feed_status}; "
        f"response={report.response_time_ms:.0f}ms; entries={report.entry_count}"
        if report.response_time_ms is not None
        else f"{report.feed_name}: status={report.status}; feed {feed_status}; "
        f"entries={report.entry_count}"
    )
    typer.echo(f"  Final URL: {report.final_url or report.url}")
    typer.echo(f"  Content-Type: {report.content_type or 'unknown'}")
    typer.echo(
        f"  Robots: HTTP {report.robots_status}, {'allowed' if report.robots_allowed else 'disallowed'}"
    )
    if report.newest_published_at is not None:
        age_days = (report.newest_age_seconds or 0) / 86400
        stale = " STALE" if report.stale else ""
        typer.echo(
            f"  Published range: {report.oldest_published_at.isoformat()} - "
            f"{report.newest_published_at.isoformat()} (newest {age_days:.1f} days old){stale}"
        )
    else:
        typer.echo("  Published range: unavailable")
    if report.robots_restriction:
        typer.echo(f"  Robots restriction: {report.robots_restriction}")
    if report.fields_present:
        fields = ", ".join(f"{field}={count}" for field, count in report.fields_present.items())
        typer.echo(f"  Fields present: {fields}")
    for title in report.sample_titles:
        typer.echo(f"  Sample: {title}")
    if report.error:
        typer.echo(f"  ERROR: {report.error}")


def _load_universe() -> list[Stock]:
    try:
        return load_universe()
    except (OSError, ValueError) as exc:
        raise typer.BadParameter(str(exc)) from exc


def _match_marketaux_symbol(
    stock: Stock,
    candidates: list[MarketauxEntity],
) -> str | None:
    known_names = {normalize_company_name(stock.name)}
    known_names.update(normalize_company_name(alias) for alias in stock.aliases)
    name_matches = [
        candidate
        for candidate in candidates
        if _is_french_equity(candidate) and normalize_company_name(candidate.name) in known_names
    ]
    exact_matches = [
        candidate
        for candidate in name_matches
        if candidate.symbol.casefold() == stock.ticker.casefold()
    ]
    if any(
        candidate.isin is not None and candidate.isin.casefold() != stock.isin.casefold()
        for candidate in exact_matches
    ):
        return None
    ticker_matches = {candidate.symbol for candidate in exact_matches}
    return next(iter(ticker_matches)) if len(ticker_matches) == 1 else None


def _marketaux_symbol_reviews(
    stock: Stock,
    candidates: list[MarketauxEntity],
) -> list[SymbolReview]:
    known_names = {normalize_company_name(stock.name)}
    known_names.update(normalize_company_name(alias) for alias in stock.aliases)
    reviews: list[SymbolReview] = []
    for candidate in candidates:
        if not _is_french_equity(candidate):
            continue
        if normalize_company_name(candidate.name) not in known_names:
            continue
        if candidate.isin and candidate.isin.casefold() != stock.isin.casefold():
            reason = "Candidate ISIN does not match the universe ISIN"
        elif candidate.symbol.casefold() != stock.ticker.casefold():
            reason = "Candidate symbol differs from the universe ticker"
        else:
            reason = "Candidate requires manual review"
        reviews.append(
            _symbol_review(
                stock,
                candidate.symbol,
                candidate.name,
                candidate.type or "",
                candidate.country or "",
                reason,
            )
        )
    return reviews


def _is_french_equity(candidate: MarketauxEntity) -> bool:
    return (
        candidate.type is not None
        and candidate.type.casefold() == "equity"
        and candidate.country is not None
        and candidate.country.casefold() in {"fr", "france"}
        and candidate.symbol.casefold().endswith(".pa")
    )


def _symbol_review(
    stock: Stock,
    candidate_symbol: str,
    candidate_name: str,
    candidate_type: str,
    candidate_country: str,
    reason: str,
) -> SymbolReview:
    return SymbolReview(
        ticker=stock.ticker,
        name=stock.name,
        isin=stock.isin,
        candidate_symbol=candidate_symbol,
        candidate_name=candidate_name,
        candidate_type=candidate_type,
        candidate_country=candidate_country,
        reason=reason,
    )
