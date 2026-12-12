"""Idempotent Parquet storage for daily market factor observations."""

import logging
import math
import os
import tempfile
from pathlib import Path

import pandas as pd

FACTOR_PRICE_COLUMNS = ("factor", "date", "open", "high", "low", "close", "volume")
logger = logging.getLogger(__name__)


def upsert_factor_prices(prices: pd.DataFrame, path: Path) -> int:
    """Insert or replace factor rows keyed by factor and date."""
    normalized = _normalize_factor_prices(prices)
    path.parent.mkdir(parents=True, exist_ok=True)

    if path.exists():
        existing = _normalize_factor_prices(pd.read_parquet(path))
        normalized = pd.concat([existing, normalized], ignore_index=True)

    normalized = (
        normalized.drop_duplicates(subset=["factor", "date"], keep="last")
        .sort_values(["factor", "date"])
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


def read_factor_prices(path: Path) -> pd.DataFrame:
    """Read normalized market factor rows from Parquet."""
    return pd.read_parquet(path)


def _normalize_factor_prices(prices: pd.DataFrame) -> pd.DataFrame:
    missing_columns = set(FACTOR_PRICE_COLUMNS) - set(prices.columns)
    if missing_columns:
        raise ValueError(f"Factor data is missing columns: {', '.join(sorted(missing_columns))}")
    if prices.empty:
        raise ValueError("Cannot store an empty factor dataset")

    normalized = prices.loc[:, FACTOR_PRICE_COLUMNS].copy()
    normalized["factor"] = normalized["factor"].astype(str)
    normalized["date"] = pd.to_datetime(normalized["date"], errors="raise").dt.date
    for column in ("open", "high", "low", "close", "volume"):
        normalized[column] = pd.to_numeric(normalized[column], errors="raise")

    missing_closes = normalized["close"].isna()
    if missing_closes.any():
        logger.warning(
            "Ignoring %d incomplete factor rows with no close price",
            int(missing_closes.sum()),
        )
        normalized = normalized.loc[~missing_closes].copy()
    if normalized.empty:
        raise ValueError("Factor dataset contains no rows with a close price")
    for column in ("open", "high", "low", "close", "volume"):
        if not normalized[column].map(math.isfinite).all():
            raise ValueError(f"Factor column '{column}' contains non-finite values")
    if normalized["volume"].lt(0).any():
        raise ValueError("Factor volume values cannot be negative")
    return normalized
