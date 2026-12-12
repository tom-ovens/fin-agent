from datetime import date

import pandas as pd

from finagent.validation import validate_factor_prices, validate_prices


def make_prices(dates, ticker="TICKER.PA"):
    return pd.DataFrame(
        {
            "ticker": [ticker] * len(dates),
            "date": dates,
            "open": [10] * len(dates),
            "high": [12] * len(dates),
            "low": [9] * len(dates),
            "close": [11] * len(dates),
            "volume": [100] * len(dates),
        }
    )


def test_validation_rejects_negative_values_and_duplicate_keys():
    prices = make_prices([date(2024, 1, 2), date(2024, 1, 2)])
    prices.loc[0, "volume"] = -1

    report = validate_prices(prices, ["TICKER.PA"])

    assert not report.is_valid
    assert {issue.code for issue in report.issues} >= {
        "duplicate_ticker_date",
        "negative_price_values",
    }


def test_validation_requires_all_universe_tickers():
    report = validate_prices(make_prices([date(2024, 1, 2)]), ["TICKER.PA", "MISSING.PA"])

    assert not report.is_valid
    assert any(issue.code == "missing_universe_tickers" for issue in report.issues)


def test_validation_warns_when_gap_exceeds_five_business_days():
    prices = make_prices([date(2024, 1, 5), date(2024, 1, 16)])

    report = validate_prices(prices, ["TICKER.PA"])

    assert report.is_valid
    assert any(issue.code == "large_business_day_gap" for issue in report.issues)


def test_factor_validation_detects_missing_factor_and_duplicate_keys():
    factors = pd.DataFrame(
        {
            "factor": ["cac40", "cac40"],
            "date": [date(2024, 1, 2), date(2024, 1, 2)],
            "open": [100.0, 100.0],
            "high": [102.0, 102.0],
            "low": [99.0, 99.0],
            "close": [101.0, 101.0],
            "volume": [0, 0],
        }
    )

    report = validate_factor_prices(factors, ["cac40", "vix"])

    assert not report.is_valid
    assert {issue.code for issue in report.issues} == {
        "duplicate_factor_date",
        "missing_factors",
    }
