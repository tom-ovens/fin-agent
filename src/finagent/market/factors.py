"""Load the user-confirmed market factor universe."""

import csv
from datetime import date
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

FACTORS_PATH = Path(__file__).resolve().parents[3] / "data" / "universe" / "factors.csv"
FACTOR_COLUMNS = ("factor", "symbol", "description", "unit", "move_measure")


class MarketFactor(BaseModel):
    """A user-confirmed provider symbol and its movement convention."""

    model_config = ConfigDict(frozen=True)

    factor: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    description: str = Field(min_length=1)
    unit: str = Field(min_length=1)
    move_measure: Literal["percentage_return", "basis_points"]


def factor_history_start(target: date) -> date:
    """Return the start of the rolling calendar year ending on target."""
    return (pd.Timestamp(target) - pd.DateOffset(years=1)).date()


def load_factors(path: Path = FACTORS_PATH) -> list[MarketFactor]:
    """Load factor symbols from CSV and reject empty or duplicate universes."""
    if not path.is_file():
        raise FileNotFoundError(f"Factor universe not found: {path}")
    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        rows = [line for line in csv_file if line.strip() and not line.lstrip().startswith("#")]

    reader = csv.DictReader(rows)
    if reader.fieldnames is None:
        raise ValueError("Factor CSV must include a header row")
    missing_columns = set(FACTOR_COLUMNS) - set(reader.fieldnames)
    if missing_columns:
        raise ValueError(f"Factor CSV is missing columns: {', '.join(sorted(missing_columns))}")
    factors = [MarketFactor.model_validate(row) for row in reader]
    if not factors:
        raise ValueError("Factor universe must contain at least one confirmed symbol")
    names = [factor.factor for factor in factors]
    symbols = [factor.symbol for factor in factors]
    if len(names) != len(set(names)):
        raise ValueError("Factor universe contains duplicate factor names")
    if len(symbols) != len(set(symbols)):
        raise ValueError("Factor universe contains duplicate provider symbols")
    return factors
