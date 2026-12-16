from datetime import date

import pandas as pd

from finagent.market.factor_storage import read_factor_prices, upsert_factor_prices
from finagent.market.factors import factor_history_start, load_factors


def test_loads_only_confirmed_factor_symbols():
    factors = load_factors()

    assert {factor.symbol for factor in factors} == {"^FCHI", "BZ=F", "EURUSD=X", "^VIX"}
    assert "yield" not in {factor.factor for factor in factors}


def test_factor_history_start_handles_leap_day():
    assert factor_history_start(date(2024, 2, 29)) == date(2023, 2, 28)


def test_factor_storage_is_idempotent_and_keeps_a_separate_schema(tmp_path):
    path = tmp_path / "factor_prices.parquet"
    initial = pd.DataFrame(
        {
            "factor": ["cac40", "cac40"],
            "date": [date(2025, 1, 2), date(2025, 1, 3)],
            "open": [100.0, 101.0],
            "high": [102.0, 103.0],
            "low": [99.0, 100.0],
            "close": [101.0, 102.0],
            "volume": [0, 0],
        }
    )
    replacement = initial.iloc[[1]].assign(close=104.0)

    assert upsert_factor_prices(initial, path) == 2
    assert upsert_factor_prices(replacement, path) == 2

    stored = read_factor_prices(path)
    assert list(stored.columns) == [
        "factor",
        "date",
        "open",
        "high",
        "low",
        "close",
        "volume",
    ]
    assert stored.iloc[-1]["close"] == 104.0
