"""Time-windowed retrieval of news candidates for individual stock moves."""

import json
import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

import pandas as pd
from pydantic import BaseModel, ConfigDict, model_validator

from finagent.exposures import Exposure
from finagent.moves import MarketMove

PARIS_TIME = ZoneInfo("Europe/Paris")
CLOSE_TIME = time(17, 30)


class NewsWindow(BaseModel):
    """Publication window bounded by two timezone-aware close timestamps."""

    model_config = ConfigDict(frozen=True)

    start: datetime
    end: datetime

    @model_validator(mode="after")
    def validate_order(self) -> "NewsWindow":
        for value in (self.start, self.end):
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("news window timestamps must be timezone-aware")
        if self.start >= self.end:
            raise ValueError("news window start must be earlier than end")
        return self


class NewsCandidate(BaseModel):
    """One article matching a move, with a transparent relevance reason."""

    model_config = ConfigDict(frozen=True)

    title: str
    url: str
    source: str
    publisher: str | None = None
    published_at: datetime
    match_type: str
    why: str


def news_window_for_move(
    prices: pd.DataFrame,
    ticker: str,
    target_date: date,
) -> NewsWindow:
    """Build the previous-trading-close-to-current-close Paris time window."""
    required = {"ticker", "date", "close"}
    missing = required - set(prices.columns)
    if missing:
        raise ValueError(f"Prices are missing columns: {', '.join(sorted(missing))}")
    ticker_prices = prices.loc[
        prices["ticker"].astype(str) == ticker,
        ["date", "close"],
    ].copy()
    ticker_prices["date"] = pd.to_datetime(ticker_prices["date"], errors="raise").dt.date
    ticker_prices["close"] = pd.to_numeric(ticker_prices["close"], errors="raise")
    ticker_prices = ticker_prices.loc[
        ticker_prices["close"].map(math.isfinite),
        ["date"],
    ]
    available_dates = sorted(set(ticker_prices["date"]))
    previous_dates = [value for value in available_dates if value < target_date]
    if target_date not in available_dates or not previous_dates:
        raise ValueError(f"Cannot determine close window for {ticker} on {target_date}")

    previous_date = previous_dates[-1]
    start = datetime.combine(previous_date, CLOSE_TIME, tzinfo=PARIS_TIME).astimezone(UTC)
    end = datetime.combine(target_date, CLOSE_TIME, tzinfo=PARIS_TIME).astimezone(UTC)
    return NewsWindow(start=start, end=end)


def candidate_news(
    move: MarketMove,
    window: NewsWindow,
    news: pd.DataFrame,
    exposures: Sequence[Exposure],
    *,
    sector: str,
    limit: int = 10,
) -> list[NewsCandidate]:
    """Return in-window articles ranked by direct, sector, then theme relevance."""
    if move.asset_type != "stock":
        raise ValueError("Candidate news retrieval requires a stock move")
    if limit < 1:
        raise ValueError("limit must be at least one")

    exposure_targets = {
        exposure.theme: exposure.ticker_or_sector
        for exposure in exposures
        if exposure.ticker_or_sector in {move.asset, sector}
    }
    candidates: list[tuple[int, float, NewsCandidate]] = []
    start = pd.Timestamp(window.start).tz_convert("UTC")
    end = pd.Timestamp(window.end).tz_convert("UTC")

    for _, row in news.iterrows():
        published_at = pd.to_datetime(row.get("published_at"), errors="coerce", utc=True)
        if pd.isna(published_at) or published_at <= start or published_at > end:
            continue
        title = _text_value(row.get("title"))
        url = _text_value(row.get("url"))
        source = _text_value(row.get("source"))
        if not title or not url or not source:
            continue

        tickers = _ticker_tags(row)
        sectors = _string_tags(row.get("sectors"))
        themes = _string_tags(row.get("themes"))
        if move.asset in tickers:
            priority = 0
            match_type = "ticker"
            why = f"direct ticker match: {move.asset}"
        elif sector in sectors:
            priority = 1
            match_type = "sector"
            why = f"sector match: {sector}"
        else:
            linked = sorted(set(themes) & exposure_targets.keys())
            if not linked:
                continue
            priority = 2
            match_type = "theme"
            theme = linked[0]
            why = f"theme exposure: {theme} -> {exposure_targets[theme]}"

        candidate = NewsCandidate(
            title=title,
            url=url,
            source=source,
            publisher=_text_value(row.get("publisher")) or None,
            published_at=published_at.to_pydatetime(),
            match_type=match_type,
            why=why,
        )
        candidates.append((priority, -published_at.timestamp(), candidate))

    candidates.sort(key=lambda result: (result[0], result[1], result[2].title.casefold()))
    return [candidate for _, _, candidate in candidates[:limit]]


def _ticker_tags(row: pd.Series) -> set[str]:
    tags = _string_tags(row.get("tickers"))
    if tags:
        return tags
    entities = row.get("entities")
    decoded = _decode_list(entities)
    return {
        str(entity["symbol"])
        for entity in decoded
        if isinstance(entity, dict) and isinstance(entity.get("symbol"), str)
    }


def _string_tags(value: object) -> set[str]:
    decoded = _decode_list(value)
    if not isinstance(decoded, list) or not all(isinstance(item, str) for item in decoded):
        raise TypeError("News tags must be stored as arrays of strings")
    return set(decoded)


def _decode_list(value: object) -> object:
    if value is None:
        return []
    if isinstance(value, str):
        return json.loads(value)
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    to_list = getattr(value, "tolist", None)
    if callable(to_list):
        return to_list()
    if isinstance(value, float) and math.isnan(value):
        return []
    if pd.isna(value):
        return []
    raise TypeError("News metadata list fields must contain arrays")


def _text_value(value: object) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value).strip()
