"""Load and validate the hand-curated news-to-company exposure map."""

import csv
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from finagent.news.tagging import DEFAULT_THEMES_PATH, load_themes
from finagent.universe import UNIVERSE_PATH, Stock, load_universe

DEFAULT_EXPOSURES_PATH = UNIVERSE_PATH.parent / "exposures.csv"
EXPOSURE_COLUMNS = ("theme", "ticker_or_sector", "direction", "note")


class Exposure(BaseModel):
    """Approximate relationship between one theme and a ticker or sector."""

    model_config = ConfigDict(frozen=True)

    theme: str = Field(min_length=1)
    ticker_or_sector: str = Field(min_length=1)
    direction: Literal["positive", "negative", "mixed"]
    note: str = Field(min_length=1)


def load_exposures(
    path: Path = DEFAULT_EXPOSURES_PATH,
    *,
    stocks: list[Stock] | None = None,
    themes_path: Path = DEFAULT_THEMES_PATH,
) -> list[Exposure]:
    """Load exposures, rejecting unknown themes, tickers, and sectors."""
    if not path.is_file():
        raise FileNotFoundError(f"Exposure map not found: {path}")

    universe = stocks if stocks is not None else load_universe()
    known_tickers = {stock.ticker for stock in universe}
    known_sectors = {stock.sector for stock in universe}
    known_themes = set(load_themes(themes_path))
    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        rows = [line for line in csv_file if line.strip() and not line.lstrip().startswith("#")]

    reader = csv.DictReader(rows)
    if reader.fieldnames is None:
        raise ValueError("Exposure CSV must include a header row")
    missing_columns = set(EXPOSURE_COLUMNS) - set(reader.fieldnames)
    if missing_columns:
        raise ValueError(f"Exposure CSV is missing columns: {', '.join(sorted(missing_columns))}")

    exposures = [Exposure.model_validate(row) for row in reader]
    seen: set[tuple[str, str]] = set()
    for exposure in exposures:
        if exposure.theme not in known_themes:
            raise ValueError(f"Unknown exposure theme: {exposure.theme}")
        target = exposure.ticker_or_sector
        if target not in known_tickers and target not in known_sectors:
            raise ValueError(f"Unknown exposure ticker or sector: {target}")
        key = (exposure.theme, target)
        if key in seen:
            raise ValueError(f"Duplicate exposure mapping: {exposure.theme} -> {target}")
        seen.add(key)
    return exposures
