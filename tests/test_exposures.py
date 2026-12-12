import pytest

from finagent.exposures import load_exposures
from finagent.news.tagging import DEFAULT_THEMES_PATH
from finagent.universe import Stock


def _stock(ticker: str = "ONE.PA", sector: str = "Energy") -> Stock:
    return Stock(
        ticker=ticker,
        name="One Company",
        isin=f"ISIN-{ticker}",
        sector=sector,
    )


def _write_map(path, target: str) -> None:
    path.write_text(
        f"theme,ticker_or_sector,direction,note\noil_energy,{target},mixed,Approximate seed\n",
        encoding="utf-8",
    )


def test_exposure_loader_accepts_known_tickers_and_sectors(tmp_path):
    path = tmp_path / "exposures.csv"
    path.write_text(
        "# hand-curated seed\n"
        "theme,ticker_or_sector,direction,note\n"
        "oil_energy,Energy,mixed,Approximate\n",
        encoding="utf-8",
    )

    exposures = load_exposures(path, stocks=[_stock()])

    assert len(exposures) == 1
    assert exposures[0].ticker_or_sector == "Energy"


@pytest.mark.parametrize("target", ["MISSING.PA", "Unknown Sector"])
def test_exposure_loader_rejects_unknown_targets(tmp_path, target):
    path = tmp_path / "exposures.csv"
    _write_map(path, target)

    with pytest.raises(ValueError, match="Unknown exposure ticker or sector"):
        load_exposures(path, stocks=[_stock()])


def test_exposure_loader_rejects_unknown_themes(tmp_path):
    path = tmp_path / "exposures.csv"
    path.write_text(
        "theme,ticker_or_sector,direction,note\nmade_up_theme,Energy,mixed,Approximate\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Unknown exposure theme"):
        load_exposures(path, stocks=[_stock()], themes_path=DEFAULT_THEMES_PATH)
