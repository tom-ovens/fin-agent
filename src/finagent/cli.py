"""Command-line interface for market data ingestion and validation."""

from datetime import date
from pathlib import Path
from typing import Annotated

import typer

from finagent.market.base import MarketDataProvider
from finagent.market.yahoo import YahooFinanceProvider
from finagent.news.base import MarketauxEntity, NewsItem, NewsQuery
from finagent.news.marketaux import (
    DEFAULT_NEWS_LIMIT,
    MarketauxLimitReached,
    MarketauxProvider,
)
from finagent.news.rss import RssProvider
from finagent.news.storage import read_news, upsert_news
from finagent.storage import read_prices, upsert_prices
from finagent.universe import (
    UNIVERSE_PATH,
    Stock,
    SymbolReview,
    load_universe,
    update_marketaux_symbols,
    write_symbol_review,
)
from finagent.validation import normalize_company_name, validate_news, validate_prices

app = typer.Typer(help="Ingest and validate CAC 40 daily market data.")
PRICES_PATH = Path("data/parquet/prices.parquet")
NEWS_PATH = Path("data/parquet/news.parquet")
SYMBOL_REVIEW_PATH = Path("data/universe/symbol_review.csv")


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


@app.command("validate")
def validate() -> None:
    """Validate stored prices and news metadata."""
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
    if NEWS_PATH.is_file():
        reports.append(validate_news(read_news(NEWS_PATH)))
    else:
        typer.echo(f"INFO: No stored news at {NEWS_PATH}; news checks skipped.")

    for report in reports:
        for issue in report.issues:
            typer.echo(f"{issue.severity.upper()}: {issue.message}")

    if any(not report.is_valid for report in reports):
        raise typer.Exit(code=1)
    if all(not report.issues for report in reports):
        typer.echo("Price and news data validation passed.")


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
) -> None:
    """Fetch news metadata and idempotently store it in Parquet."""
    if provider_name not in {"rss", "marketaux", "all"}:
        raise typer.BadParameter("provider must be one of: rss, marketaux, all")

    universe = _load_universe()
    items: list[NewsItem] = []
    stopped_reason: str | None = None
    quota_remaining: int | None = None

    if provider_name in {"rss", "all"}:
        with RssProvider(stocks=universe) as rss_provider:
            result = rss_provider.fetch_news(
                NewsQuery(
                    published_after=since,
                    symbols=[stock.ticker for stock in universe],
                    language="fr",
                    limit=DEFAULT_NEWS_LIMIT,
                )
            )
        items.extend(result.items)

    if provider_name in {"marketaux", "all"}:
        symbols = [
            stock.marketaux_symbol
            for stock in universe
            if stock.marketaux_symbol and stock.marketaux_symbol.endswith(".PA")
        ]
        unresolved = [
            stock
            for stock in universe
            if not stock.marketaux_symbol or not stock.marketaux_symbol.endswith(".PA")
        ]
        if unresolved:
            names = ", ".join(stock.name for stock in unresolved)
            typer.echo(f"WARNING: Skipping companies without a Marketaux symbol: {names}", err=True)

        if not symbols:
            message = "No Marketaux symbols found; run resolve-symbols first"
            if provider_name == "marketaux":
                raise typer.BadParameter(message)
            typer.echo(f"WARNING: {message}; Marketaux was skipped.", err=True)
        else:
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
                            symbols=symbols,
                            published_after=since,
                            language="en",
                            limit=DEFAULT_NEWS_LIMIT,
                        )
                    )
                items.extend(result.items)
                stopped_reason = result.stopped_reason
                quota_remaining = result.quota_remaining

    row_count = upsert_news(items, NEWS_PATH)
    typer.echo(f"Stored {row_count} unique news items in {NEWS_PATH}.")
    if stopped_reason:
        typer.echo(
            f"WARNING: News pagination stopped early: {stopped_reason}. "
            f"Remaining Marketaux quota: {quota_remaining}.",
            err=True,
        )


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
