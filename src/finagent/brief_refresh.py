"""Refresh a daily brief using bounded public-source requests."""

import logging
import math
import threading
import time
from datetime import date, datetime, timedelta
from datetime import time as clock_time
from itertools import pairwise
from pathlib import Path
from typing import Protocol
from zoneinfo import ZoneInfo

import pandas as pd
from yfinance.exceptions import YFException

from finagent.api.service import RetrievalService
from finagent.brief_sources import BriefSourceRefresher
from finagent.market.base import MarketDataProvider
from finagent.market.factor_storage import read_factor_prices, upsert_factor_prices
from finagent.market.factors import factor_history_start, load_factors
from finagent.moves import Z_SCORE_WINDOW, MarketMove, brief_focus_tickers, compute_daily_moves
from finagent.storage import PRICE_COLUMNS, read_prices, upsert_prices

logger = logging.getLogger(__name__)
PARIS = ZoneInfo("Europe/Paris")
PRICE_LOOKBACK_DAYS = 160
REFRESH_INTERVAL_SECONDS = 300


class SourceRefresher(Protocol):
    def refresh(
        self, retrieval: RetrievalService, tickers: list[str], target: date
    ) -> tuple[RetrievalService, list[str]]: ...


def _read_prices(path: Path) -> pd.DataFrame:
    if not path.is_file():
        return pd.DataFrame(columns=PRICE_COLUMNS)
    return read_prices(path)


def _moves(prices: pd.DataFrame, tickers: set[str], target: date) -> list[MarketMove]:
    return [
        move
        for move in compute_daily_moves(prices, pd.DataFrame(), [], target)
        if move.asset in tickers
    ]


def _latest_comparable_date(prices: pd.DataFrame, tickers: set[str], latest: date) -> date | None:
    if prices.empty:
        return None
    dates = pd.to_datetime(prices["date"], errors="raise").dt.date
    for candidate in sorted(set(dates.loc[dates.le(latest)]), reverse=True):
        if _moves(prices, tickers, candidate):
            return candidate
    return None


def _needs_score_history(prices: pd.DataFrame, moves: list[MarketMove], target: date) -> bool:
    missing = {move.asset for move in moves if move.z_score is None}
    if not missing:
        return False
    rows = prices.loc[prices["ticker"].isin(missing), ["ticker", "date", "close"]].copy()
    rows["date"] = pd.to_datetime(rows["date"], errors="raise").dt.date
    rows["close"] = pd.to_numeric(rows["close"], errors="raise")
    rows = rows.loc[rows["date"].lt(target)].dropna(subset=["close"]).sort_values("date")
    for ticker in missing:
        closes = rows.loc[rows["ticker"].eq(ticker), "close"]
        valid_returns = int(closes.shift().iloc[1:].ne(0).sum())
        if valid_returns < Z_SCORE_WINDOW:
            return True
    return False


def _valid_download(
    rows: pd.DataFrame, tickers: set[str], start: date, end: date
) -> tuple[pd.DataFrame, int]:
    missing = set(PRICE_COLUMNS) - set(rows.columns)
    if missing:
        raise ValueError(f"Price provider omitted columns: {', '.join(sorted(missing))}")
    rows = rows.loc[:, PRICE_COLUMNS].copy()
    parsed = pd.to_datetime(rows["date"], errors="coerce")
    rows["date"] = parsed.dt.date
    valid = parsed.notna() & rows["ticker"].isin(tickers) & rows["date"].between(start, end)
    for name in ("open", "high", "low", "close", "volume"):
        rows[name] = pd.to_numeric(rows[name], errors="coerce")
        valid &= rows[name].map(
            lambda value: pd.notna(value) and math.isfinite(value) and value >= 0
        )
    rejected = int((~valid).sum())
    rows = rows.loc[valid]
    if rows.duplicated(["ticker", "date"]).any():
        raise ValueError("Price provider returned duplicate ticker/date rows")
    return rows, rejected


class BriefRefresher:
    """Fetch missing closed-session prices and refresh public source evidence."""

    def __init__(
        self,
        prices: MarketDataProvider,
        sources: SourceRefresher | None = None,
        *,
        factor_prices: MarketDataProvider | None = None,
    ) -> None:
        self.prices = prices
        self.factor_prices = factor_prices
        self.sources = sources or BriefSourceRefresher()
        self._lock = threading.Lock()
        self._attempted: dict[date, tuple[float, list[str]]] = {}
        self._factor_attempted: dict[date, tuple[float, list[str]]] = {}
        self._company_attempted: dict[tuple[str, date], tuple[float, list[str]]] = {}

    def refresh_company_prices(
        self, root: Path, ticker: str, as_of: date, *, now: datetime | None = None
    ) -> list[str]:
        """Backfill missing company history without replacing existing price rows."""
        with self._lock:
            current = now or datetime.now(PARIS)
            if current.tzinfo is None or current.utcoffset() is None:
                raise ValueError("Current time must include a timezone")
            current = current.astimezone(PARIS)
            last_closed = current.date()
            if current.time() < clock_time(17, 40):
                last_closed -= timedelta(days=1)
            target = min(as_of, last_closed)
            start = max(date(1970, 1, 1), factor_history_start(as_of))
            if target < start:
                return ["No closed market session is available in the requested price window."]
            path = root / "data" / "parquet" / "prices.parquet"
            stored = _read_prices(path)

            def incomplete(prices: pd.DataFrame) -> bool:
                rows = prices.loc[prices["ticker"].eq(ticker)]
                dates = pd.to_datetime(rows["date"], errors="raise").dt.date
                days = sorted(set(dates.loc[dates.between(start, target)]))
                return (
                    not days
                    or days[0] > start + timedelta(days=7)
                    or days[-1] < target - timedelta(days=7)
                    or any(
                        len(pd.bdate_range(left, right)) - 2 > 5 for left, right in pairwise(days)
                    )
                )

            if not incomplete(stored):
                return []
            key = (ticker, target)
            attempted_at, previous_warnings = self._company_attempted.get(key, (-math.inf, []))
            if time.monotonic() - attempted_at < REFRESH_INTERVAL_SECONDS:
                return previous_warnings
            warnings: list[str] = []
            try:
                downloaded = self.prices.fetch_prices(
                    [ticker], start=start, end=target + timedelta(days=1)
                )
                valid, rejected = _valid_download(downloaded, {ticker}, start, target)
                if rejected:
                    warnings.append(f"Discarded {rejected} invalid company price rows.")
                if not stored.empty and not valid.empty:
                    dates = pd.to_datetime(stored["date"], errors="raise").dt.date
                    keys = set(zip(stored["ticker"], dates, strict=True))
                    valid = valid.loc[
                        [
                            (symbol, day) not in keys
                            for symbol, day in zip(valid["ticker"], valid["date"], strict=True)
                        ]
                    ]
                if not valid.empty:
                    upsert_prices(valid, path)
                if incomplete(_read_prices(path)):
                    warnings.append("Company price history is incomplete for the requested year.")
            except (OSError, RuntimeError, ValueError, YFException) as exc:
                logger.warning("Company price refresh failed: %s", exc)
                warnings.append(f"Company price refresh failed: {exc}")
            self._company_attempted[key] = (time.monotonic(), warnings)
            return warnings

    def prepare(
        self, retrieval: RetrievalService, requested: date, *, now: datetime | None = None
    ) -> tuple[date | None, RetrievalService, list[str]]:
        with self._lock:
            return self._prepare(retrieval, requested, now=now)

    def _prepare(
        self, retrieval: RetrievalService, requested: date, *, now: datetime | None
    ) -> tuple[date | None, RetrievalService, list[str]]:
        current = now or datetime.now(PARIS)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ValueError("Current time must include a timezone")
        current = current.astimezone(PARIS)
        last_closed = current.date()
        if current.time() < clock_time(17, 40):
            last_closed -= timedelta(days=1)
        target = min(requested, last_closed)
        warnings: list[str] = []
        if target != requested:
            warnings.append(
                f"The requested date {requested} is not a completed market day; "
                f"using dates no later than {target}."
            )
        tickers = set(retrieval.stocks)
        path = retrieval.root / "data" / "parquet" / "prices.parquet"
        prices = _read_prices(path)
        moves = _moves(prices, tickers, target)
        attempted_at, previous_warnings = self._attempted.get(target, (-math.inf, []))
        recent_attempt = time.monotonic() - attempted_at
        needs_refresh = len(moves) < len(tickers) or _needs_score_history(prices, moves, target)
        if needs_refresh and recent_attempt >= REFRESH_INTERVAL_SECONDS:
            start = max(date(1970, 1, 1), target - timedelta(days=PRICE_LOOKBACK_DAYS))
            warning_start = len(warnings)
            try:
                downloaded = self.prices.fetch_prices(
                    sorted(tickers), start=start, end=target + timedelta(days=1)
                )
                valid, rejected = _valid_download(downloaded, tickers, start, target)
                if rejected:
                    warnings.append(f"Discarded {rejected} invalid or unavailable price rows.")
                if not valid.empty:
                    if not prices.empty:
                        existing = prices.loc[:, ["ticker", "date"]].copy()
                        existing["date"] = pd.to_datetime(existing["date"], errors="raise").dt.date
                        keys = set(existing.itertuples(index=False, name=None))
                        valid = valid.loc[
                            [
                                (ticker, day) not in keys
                                for ticker, day in zip(valid["ticker"], valid["date"], strict=True)
                            ]
                        ]
                    if not valid.empty:
                        upsert_prices(valid, path)
                        prices = _read_prices(path)
                else:
                    warnings.append("Yahoo Finance returned no usable price rows for this window.")
                self._attempted[target] = (time.monotonic(), warnings[warning_start:])
            except (OSError, RuntimeError, ValueError, YFException) as exc:
                logger.warning("Price refresh failed: %s", exc)
                warnings.append(f"Price refresh failed: {exc}")
        elif needs_refresh:
            warnings.extend(previous_warnings)
        effective = _latest_comparable_date(prices, tickers, target)
        if effective is None:
            warnings.append(f"No comparable price data is available on or before {target}.")
            return None, retrieval, warnings
        if effective != requested:
            warnings.append(
                f"Requested {requested}; using the latest available prior trading day: {effective}."
            )
        moves = _moves(prices, tickers, effective)
        coverage = len(moves)
        if coverage < len(tickers):
            warnings.append(f"Comparable closes available for {coverage} of {len(tickers)} stocks.")
        missing_scores = sum(move.z_score is None for move in moves)
        if missing_scores:
            warnings.append(
                f"Z-scores unavailable for {missing_scores} of {coverage} stocks "
                "(insufficient history or zero historical volatility)."
            )
        if self.factor_prices is not None:
            warnings.extend(self._refresh_factors(retrieval.root, effective, current.date()))
        retrieval, source_warnings = self.sources.refresh(
            retrieval, brief_focus_tickers(moves), effective
        )
        warnings.extend(source_warnings)
        return effective, retrieval, warnings

    def _refresh_factors(self, root: Path, target: date, today: date) -> list[str]:
        factors = load_factors()
        symbols = {factor.symbol: factor.factor for factor in factors}
        path = root / "data" / "parquet" / "factor_prices.parquet"
        stored = read_factor_prices(path) if path.is_file() else pd.DataFrame()
        start = factor_history_start(target)
        if not stored.empty:
            dates = pd.to_datetime(stored["date"], errors="raise").dt.date
            available = stored.loc[dates.le(target)].copy()
            available["date"] = dates.loc[dates.le(target)]
            complete = all(
                not (rows := available.loc[available["factor"].eq(factor)]).empty
                and rows["date"].min() <= start + timedelta(days=7)
                and rows["date"].max() == target
                for factor in symbols.values()
            )
            if complete:
                return []
        attempted_at, previous_warnings = self._factor_attempted.get(target, (-math.inf, []))
        if time.monotonic() - attempted_at < REFRESH_INTERVAL_SECONDS:
            return previous_warnings
        warnings: list[str] = []
        try:
            assert self.factor_prices is not None
            downloaded = self.factor_prices.fetch_prices(
                list(symbols),
                start=max(date(1970, 1, 1), start - timedelta(days=7)),
                end=target + timedelta(days=1),
            )
            valid, rejected = _valid_download(
                downloaded, set(symbols), max(date(1970, 1, 1), start - timedelta(days=7)), target
            )
            if rejected:
                warnings.append(f"Discarded {rejected} invalid factor price rows.")
            if target == today:
                valid = valid.loc[
                    valid["ticker"].map(symbols).eq("cac40") | valid["date"].lt(today)
                ]
            if valid.empty:
                warnings.append("Yahoo Finance returned no usable market indicator data.")
            else:
                valid["factor"] = valid["ticker"].map(symbols)
                if not stored.empty:
                    old_dates = pd.to_datetime(stored["date"], errors="raise").dt.date
                    keys = set(zip(stored["factor"], old_dates, strict=True))
                    valid = valid.loc[
                        [
                            (factor, day) not in keys
                            for factor, day in zip(valid["factor"], valid["date"], strict=True)
                        ]
                    ]
                if not valid.empty:
                    upsert_factor_prices(valid.drop(columns="ticker"), path)
        except (OSError, RuntimeError, ValueError, YFException) as exc:
            logger.warning("Market indicator refresh failed: %s", exc)
            warnings.append(f"Market indicator refresh failed: {exc}")
        self._factor_attempted[target] = (time.monotonic(), warnings)
        return warnings
