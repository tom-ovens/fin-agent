from datetime import date, timedelta
from math import sqrt

import pandas as pd
import pytest

from finagent.market.factors import MarketFactor
from finagent.moves import compute_daily_moves, top8move


def _stock_prices(closes: list[float], start: date = date(2025, 1, 1)) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ticker": ["AIR.PA"] * len(closes),
            "date": [start + timedelta(days=index) for index in range(len(closes))],
            "close": closes,
        }
    )


def test_daily_move_requires_60_prior_returns_before_scoring():
    closes = [100.0]
    for index in range(1, 61):
        closes.append(closes[-1] * (1.01 if index % 2 else 1.02))
    closes.append(closes[-1] * 1.05)
    prices = _stock_prices(closes)
    early_date = prices.iloc[60]["date"]
    target_date = prices.iloc[61]["date"]

    early = compute_daily_moves(prices, pd.DataFrame(), [], early_date)[0]
    current = compute_daily_moves(prices, pd.DataFrame(), [], target_date)[0]

    assert early.z_score is None
    assert current.change_unit == "percent"
    assert current.change > 4.9
    assert current.z_score is not None and current.z_score > 2
    assert current.z_score == pytest.approx((5 - 1.5) / sqrt(15 / 59))
    future = pd.concat(
        [prices, _stock_prices([100000], start=target_date + timedelta(days=1))],
        ignore_index=True,
    )
    assert compute_daily_moves(future, pd.DataFrame(), [], target_date)[0].z_score == pytest.approx(
        current.z_score
    )


def test_daily_move_uses_previous_observed_close_across_missing_days():
    prices = _stock_prices([100.0, 110.0])
    prices.loc[1, "date"] = date(2025, 1, 6)

    move = compute_daily_moves(prices, pd.DataFrame(), [], date(2025, 1, 6))[0]

    assert move.previous_close == 100
    assert move.change == pytest.approx(10)
    assert move.z_score is None


def test_factor_basis_point_change_uses_approved_yield_convention():
    factor = MarketFactor(
        factor="yield",
        symbol="UNCONFIRMED",
        description="Test series",
        unit="percent",
        move_measure="basis_points",
    )
    observations = pd.DataFrame(
        {
            "factor": ["yield", "yield"],
            "date": [date(2025, 1, 2), date(2025, 1, 3)],
            "close": [3.9, 4.0],
        }
    )

    move = compute_daily_moves(pd.DataFrame(), observations, [factor], date(2025, 1, 3))[0]

    assert move.change == pytest.approx(10)
    assert move.change_unit == "basis_points"


def test_top8move_ranks_largest_absolute_changes_when_scores_are_unavailable():
    rows = []
    for index in range(9):
        ticker = f"STOCK{index}.PA"
        rows.extend(
            [
                {"ticker": ticker, "date": date(2025, 1, 2), "close": 100.0},
                {"ticker": ticker, "date": date(2025, 1, 3), "close": 101.0 + index},
            ]
        )

    top_moves = top8move(
        pd.DataFrame(rows),
        pd.DataFrame(),
        [],
        date(2025, 1, 3),
    )

    assert len(top_moves) == 8
    assert top_moves[0].asset == "STOCK8.PA"
    assert top_moves[-1].asset == "STOCK1.PA"
