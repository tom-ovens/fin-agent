"""Yahoo Finance market data provider."""

import logging
import time
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

import pandas as pd
import yfinance as yf

PRICE_COLUMNS = ("open", "high", "low", "close", "volume")
OUTPUT_COLUMNS = ("ticker", "date", *PRICE_COLUMNS)
logger = logging.getLogger(__name__)


class YahooFinanceProvider:
    """Fetch daily OHLCV data from Yahoo Finance."""

    def __init__(self, max_attempts: int = 3, retry_delay_seconds: float = 0.5) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if retry_delay_seconds < 0:
            raise ValueError("retry_delay_seconds cannot be negative")
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds

    def fetch_prices(
        self,
        tickers: Sequence[str],
        start: date,
        end: date | None = None,
    ) -> pd.DataFrame:
        """Download and normalize daily OHLCV data."""
        if not tickers:
            raise ValueError("At least one ticker is required")

        end_date = end or (datetime.now(UTC).date() + timedelta(days=1))
        if start >= end_date:
            raise ValueError("start must be earlier than end")

        downloaded = self._download(tickers, start, end_date)
        if downloaded.empty:
            return pd.DataFrame(columns=OUTPUT_COLUMNS)

        frames = [
            self._normalize_ticker_frame(self._select_ticker(downloaded, ticker), ticker)
            for ticker in tickers
        ]
        return pd.concat(frames, ignore_index=True).loc[:, OUTPUT_COLUMNS]

    def _download(self, tickers: Sequence[str], start: date, end: date) -> pd.DataFrame:
        for attempt in range(1, self.max_attempts + 1):
            try:
                return yf.download(
                    tickers=list(tickers),
                    start=start.isoformat(),
                    end=end.isoformat(),
                    auto_adjust=False,
                    progress=False,
                    group_by="ticker",
                    threads=False,
                    actions=False,
                )
            except Exception:
                if attempt == self.max_attempts:
                    logger.exception("Yahoo Finance download failed after %d attempts", attempt)
                    raise
                logger.warning(
                    "Yahoo Finance download failed (attempt %d/%d); retrying",
                    attempt,
                    self.max_attempts,
                    exc_info=True,
                )
                time.sleep(self.retry_delay_seconds * (2 ** (attempt - 1)))

        raise RuntimeError("Yahoo Finance download exhausted retries unexpectedly")

    @staticmethod
    def _select_ticker(downloaded: pd.DataFrame, ticker: str) -> pd.DataFrame:
        if isinstance(downloaded.columns, pd.MultiIndex):
            for level in range(downloaded.columns.nlevels):
                if ticker in downloaded.columns.get_level_values(level):
                    return downloaded.xs(ticker, axis=1, level=level, drop_level=True)
            raise ValueError(f"Yahoo Finance response did not contain ticker {ticker}")

        if downloaded.columns.nlevels != 1:
            raise ValueError("Yahoo Finance response has an unsupported column structure")
        return downloaded

    @staticmethod
    def _normalize_ticker_frame(frame: pd.DataFrame, ticker: str) -> pd.DataFrame:
        if not isinstance(frame.index, pd.DatetimeIndex):
            raise TypeError("Yahoo Finance response must have a datetime index")

        column_map = {str(column).lower(): column for column in frame.columns}
        missing_columns = set(PRICE_COLUMNS) - column_map.keys()
        if missing_columns:
            raise ValueError(
                f"Yahoo Finance response is missing columns: {', '.join(sorted(missing_columns))}"
            )

        normalized = frame.loc[:, [column_map[column] for column in PRICE_COLUMNS]].copy()
        normalized.columns = PRICE_COLUMNS
        index = frame.index
        if index.tz is not None:
            index = index.tz_convert("UTC").tz_localize(None)
        normalized.insert(0, "date", index.date)
        normalized.insert(0, "ticker", ticker)
        return normalized.loc[:, OUTPUT_COLUMNS]
