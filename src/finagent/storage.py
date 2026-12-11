"""Idempotent Parquet storage for normalized price data."""

import os
import tempfile
from pathlib import Path

import pandas as pd

PRICE_COLUMNS = ("ticker", "date", "open", "high", "low", "close", "volume")


def upsert_prices(prices: pd.DataFrame, path: Path) -> int:
    """Insert or replace price rows keyed by ticker and date; return stored row count."""
    normalized = _normalize_prices(prices)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        existing = _normalize_prices(pd.read_parquet(path))
        normalized = pd.concat([existing, normalized], ignore_index=True)

    normalized = (
        normalized.drop_duplicates(subset=["ticker", "date"], keep="last")
        .sort_values(["ticker", "date"])
        .reset_index(drop=True)
    )

    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        normalized.to_parquet(temporary_path, index=False)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()

    return len(normalized)


def read_prices(path: Path) -> pd.DataFrame:
    """Read normalized price rows from Parquet."""
    return pd.read_parquet(path)


def _normalize_prices(prices: pd.DataFrame) -> pd.DataFrame:
    missing_columns = set(PRICE_COLUMNS) - set(prices.columns)
    if missing_columns:
        raise ValueError(f"Price data is missing columns: {', '.join(sorted(missing_columns))}")
    if prices.empty:
        raise ValueError("Cannot store an empty price dataset")

    normalized = prices.loc[:, PRICE_COLUMNS].copy()
    normalized["ticker"] = normalized["ticker"].astype(str)
    normalized["date"] = pd.to_datetime(normalized["date"], errors="raise").dt.date
    return normalized
