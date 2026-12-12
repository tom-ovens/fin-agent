import csv

import pytest

from finagent.universe import (
    EXPECTED_TICKER_COUNT,
    load_universe,
    update_marketaux_symbols,
)


def write_universe(path, rows, extra_columns=None):
    fieldnames = ["ticker", "name", "isin", "sector", "aliases", *(extra_columns or [])]
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=fieldnames,
        )
        writer.writeheader()
        writer.writerows(rows)


def make_rows(count=EXPECTED_TICKER_COUNT):
    return [
        {
            "ticker": f"TICKER{i}.PA",
            "name": f"Company {i}",
            "isin": f"ISIN{i}",
            "sector": "Sector",
            "aliases": "Alias one|Alias two",
        }
        for i in range(count)
    ]


def test_load_universe_parses_aliases_and_validates_forty_rows(tmp_path):
    path = tmp_path / "cac40.csv"
    write_universe(path, make_rows())

    stocks = load_universe(path)

    assert len(stocks) == EXPECTED_TICKER_COUNT
    assert stocks[0].aliases == ["Alias one", "Alias two"]


def test_load_universe_rejects_incomplete_file(tmp_path):
    path = tmp_path / "cac40.csv"
    write_universe(path, make_rows(3))

    with pytest.raises(ValueError, match="exactly 40"):
        load_universe(path)


def test_load_universe_rejects_duplicate_tickers(tmp_path):
    path = tmp_path / "cac40.csv"
    rows = make_rows()
    rows[-1]["ticker"] = rows[0]["ticker"]
    write_universe(path, rows)

    with pytest.raises(ValueError, match="duplicate tickers"):
        load_universe(path)


def test_load_universe_reads_optional_exclude_patterns(tmp_path):
    path = tmp_path / "cac40.csv"
    rows = make_rows()
    rows[0]["exclude_patterns"] = r"\bambiguous(?: phrase| title)\b;\bother\b"
    with path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(
            csv_file,
            fieldnames=[
                "ticker",
                "name",
                "isin",
                "sector",
                "aliases",
                "exclude_patterns",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    stocks = load_universe(path)

    assert stocks[0].exclude_patterns == [
        r"\bambiguous(?: phrase| title)\b",
        r"\bother\b",
    ]


def test_load_universe_reads_optional_legal_name_and_source(tmp_path):
    path = tmp_path / "cac40.csv"
    rows = make_rows()
    rows[0]["legal_name"] = "Example Company S.A."
    rows[0]["legal_name_source"] = "https://example.test/record (fetched 2026-12-12)"
    write_universe(path, rows, ["legal_name", "legal_name_source"])

    stocks = load_universe(path)

    assert stocks[0].legal_name == "Example Company S.A."
    assert stocks[0].legal_name_source == "https://example.test/record (fetched 2026-12-12)"
    assert stocks[1].legal_name is None


def test_update_marketaux_symbols_preserves_universe_and_adds_column(tmp_path):
    path = tmp_path / "cac40.csv"
    write_universe(path, make_rows())

    update_marketaux_symbols(path, {"TICKER0.PA": "PROVIDER.EXACT"})

    stocks = load_universe(path)
    assert stocks[0].marketaux_symbol == "PROVIDER.EXACT"
    assert stocks[1].marketaux_symbol is None


def test_update_marketaux_symbols_can_clear_unverified_existing_symbols(tmp_path):
    path = tmp_path / "cac40.csv"
    rows = make_rows()
    rows[0]["marketaux_symbol"] = "UNVERIFIED.PA"
    write_universe(path, rows, ["marketaux_symbol"])

    update_marketaux_symbols(path, {}, {"TICKER0.PA"})

    stocks = load_universe(path)
    assert stocks[0].marketaux_symbol is None
