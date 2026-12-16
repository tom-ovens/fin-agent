"""Daily market moves and trailing-volatility z-scores."""

from datetime import date
from itertools import pairwise
from statistics import mean, stdev
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict

from finagent.market.factors import MarketFactor

Z_SCORE_WINDOW = 60
UNUSUAL_Z_THRESHOLD = 2.0
BRIEF_TOP_MOVES = 5


class MarketMove(BaseModel):
    """One instrument's close-to-close move and optional trailing z-score."""

    model_config = ConfigDict(frozen=True)

    asset: str
    asset_type: Literal["stock", "factor"]
    date: date
    close: float
    previous_close: float
    change: float
    change_unit: Literal["percent", "basis_points"]
    z_score: float | None = None


def brief_focus_tickers(moves: list[MarketMove]) -> list[str]:
    """Select the largest moves and every move exceeding the absolute z-score threshold."""
    ranked = sorted(moves, key=lambda move: (-abs(move.change), move.asset))
    unusual = sorted(
        (
            move
            for move in moves
            if move.z_score is not None and abs(move.z_score) > UNUSUAL_Z_THRESHOLD
        ),
        key=lambda move: (-abs(move.z_score or 0), move.asset),
    )
    return list(dict.fromkeys(move.asset for move in [*ranked[:BRIEF_TOP_MOVES], *unusual]))


def compute_daily_moves(
    stock_prices: pd.DataFrame,
    factor_prices: pd.DataFrame,
    factors: list[MarketFactor],
    target_date: date,
    *,
    z_window: int = Z_SCORE_WINDOW,
) -> list[MarketMove]:
    """Compute moves from prior observed closes, without using future returns."""
    if z_window < 2:
        raise ValueError("z_window must be at least 2")
    moves: list[MarketMove] = []
    if not stock_prices.empty:
        _require_columns(stock_prices, {"ticker", "date", "close"}, "stock prices")
        for ticker, group in stock_prices.groupby("ticker", sort=True):
            move = _move_for_series(
                group,
                key_column="ticker",
                asset=str(ticker),
                asset_type="stock",
                target_date=target_date,
                measure="percentage_return",
                z_window=z_window,
            )
            if move is not None:
                moves.append(move)

    if not factor_prices.empty:
        _require_columns(factor_prices, {"factor", "date", "close"}, "factor prices")
        factor_by_name = {factor.factor: factor for factor in factors}
        unknown_factors = set(factor_prices["factor"].dropna().astype(str)) - set(factor_by_name)
        if unknown_factors:
            raise ValueError(f"Unknown stored factors: {', '.join(sorted(unknown_factors))}")
        for name, group in factor_prices.groupby("factor", sort=True):
            factor = factor_by_name[str(name)]
            move = _move_for_series(
                group,
                key_column="factor",
                asset=factor.factor,
                asset_type="factor",
                target_date=target_date,
                measure=factor.move_measure,
                z_window=z_window,
            )
            if move is not None:
                moves.append(move)
    return moves


def top8move(
    stock_prices: pd.DataFrame,
    factor_prices: pd.DataFrame,
    factors: list[MarketFactor],
    target_date: date,
    *,
    z_window: int = Z_SCORE_WINDOW,
) -> list[MarketMove]:
    """Return the eight most unusual moves, or largest absolute changes without scores."""
    moves = compute_daily_moves(
        stock_prices,
        factor_prices,
        factors,
        target_date,
        z_window=z_window,
    )
    scored = [move for move in moves if move.z_score is not None]
    if scored:
        ranked = sorted(scored, key=lambda move: abs(move.z_score or 0), reverse=True)
    else:
        ranked = sorted(moves, key=lambda move: abs(move.change), reverse=True)
    return ranked[:8]


def _move_for_series(
    frame: pd.DataFrame,
    *,
    key_column: str,
    asset: str,
    asset_type: Literal["stock", "factor"],
    target_date: date,
    measure: Literal["percentage_return", "basis_points"],
    z_window: int,
) -> MarketMove | None:
    data = frame.loc[:, ["date", "close"]].copy()
    data["date"] = pd.to_datetime(data["date"], errors="raise").dt.date
    data["close"] = pd.to_numeric(data["close"], errors="raise")
    if data["date"].duplicated().any():
        raise ValueError(f"Duplicate {key_column}/date rows for {asset}")
    data = data.dropna(subset=["close"]).sort_values("date").reset_index(drop=True)
    current_indexes = data.index[data["date"] == target_date].tolist()
    if not current_indexes:
        return None
    current_index = current_indexes[0]
    if current_index == 0:
        return None

    closes = data["close"].astype(float).tolist()
    changes: list[float | None] = [None]
    for previous, current in pairwise(closes):
        if measure == "basis_points":
            changes.append((current - previous) * 100)
        elif previous == 0:
            changes.append(None)
        else:
            changes.append((current / previous - 1) * 100)

    current_change = changes[current_index]
    if current_change is None:
        return None
    trailing = [value for value in changes[1:current_index] if value is not None][-z_window:]
    z_score = None
    if len(trailing) == z_window:
        volatility = stdev(trailing)
        if volatility > 0:
            z_score = (current_change - mean(trailing)) / volatility

    return MarketMove(
        asset=asset,
        asset_type=asset_type,
        date=target_date,
        close=closes[current_index],
        previous_close=closes[current_index - 1],
        change=current_change,
        change_unit="basis_points" if measure == "basis_points" else "percent",
        z_score=z_score,
    )


def _require_columns(frame: pd.DataFrame, required: set[str], label: str) -> None:
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"{label} are missing columns: {', '.join(sorted(missing))}")
