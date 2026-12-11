"""Interfaces for market data providers."""

from collections.abc import Sequence
from datetime import date
from typing import Protocol

import pandas as pd


class MarketDataProvider(Protocol):
    """Fetch normalized daily market data for a set of tickers."""

    def fetch_prices(
        self,
        tickers: Sequence[str],
        start: date,
        end: date | None = None,
    ) -> pd.DataFrame:
        """Return rows with ticker, date, open, high, low, close, and volume."""
