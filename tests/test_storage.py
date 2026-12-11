from datetime import date

import pandas as pd

from finagent.storage import read_prices, upsert_prices


def make_prices(close_values):
    return pd.DataFrame(
        {
            "ticker": ["TICKER.PA"] * len(close_values),
            "date": [date(2024, 1, 2)] * len(close_values),
            "open": close_values,
            "high": close_values,
            "low": close_values,
            "close": close_values,
            "volume": [100] * len(close_values),
        }
    )


def test_upsert_prices_replaces_existing_ticker_date_and_is_idempotent(tmp_path):
    path = tmp_path / "prices.parquet"
    first = make_prices([10])
    replacement = make_prices([12])

    assert upsert_prices(first, path) == 1
    assert upsert_prices(replacement, path) == 1
    assert upsert_prices(replacement, path) == 1

    stored = read_prices(path)
    assert len(stored) == 1
    assert stored.iloc[0]["close"] == 12
