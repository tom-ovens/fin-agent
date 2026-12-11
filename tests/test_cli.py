from datetime import date
from types import SimpleNamespace

import pandas as pd
from typer.testing import CliRunner

from finagent import cli
from finagent.news.base import MarketauxEntity
from finagent.validation import ValidationReport

runner = CliRunner()


def test_ingest_prices_command_uses_provider_and_stores_rows(monkeypatch):
    provider_calls = []
    stored = []
    prices = pd.DataFrame({"ticker": ["ONE.PA"]})

    class FakeProvider:
        def fetch_prices(self, tickers, start):
            provider_calls.append((tickers, start))
            return prices

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA"), SimpleNamespace(ticker="TWO.PA")],
    )
    monkeypatch.setattr(cli, "YahooFinanceProvider", FakeProvider)
    monkeypatch.setattr(
        cli,
        "upsert_prices",
        lambda frame, path: stored.append((frame, path)) or 1,
    )

    result = runner.invoke(cli.app, ["ingest-prices", "--start", "2024-01-01"])

    assert result.exit_code == 0
    assert provider_calls == [(["ONE.PA", "TWO.PA"], date(2024, 1, 1))]
    assert stored[0][0] is prices
    assert "Stored 1 unique price rows" in result.output


def test_validate_command_reports_invalid_dataset(monkeypatch):
    report = ValidationReport(
        issues=[
            {
                "code": "missing_universe_tickers",
                "message": "No price rows found for tickers: ONE.PA",
                "severity": "error",
            }
        ]
    )
    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA")],
    )
    monkeypatch.setattr(cli, "read_prices", lambda path: pd.DataFrame())
    monkeypatch.setattr(cli, "validate_prices", lambda prices, tickers: report)

    result = runner.invoke(cli.app, ["validate"])

    assert result.exit_code == 1
    assert "ERROR: No price rows found for tickers: ONE.PA" in result.output


def test_cli_reports_incomplete_official_universe_without_traceback(monkeypatch):
    def incomplete_universe():
        raise ValueError("Universe must contain exactly 40 stocks; found 3")

    monkeypatch.setattr(cli, "load_universe", incomplete_universe)

    result = runner.invoke(cli.app, ["validate"])

    assert result.exit_code == 2
    assert "Universe must contain exactly 40 stocks; found 3" in result.output
    assert "Traceback" not in result.output


def test_resolve_symbols_saves_exact_match_and_reports_unresolved(monkeypatch, tmp_path):
    universe = [
        SimpleNamespace(
            ticker="ONE.PA",
            name="Sample Company",
            aliases=["Sample Co"],
            isin="FR0000000001",
            marketaux_symbol=None,
        ),
        SimpleNamespace(
            ticker="TWO.PA",
            name="Unresolved Company",
            aliases=[],
            isin="FR0000000002",
            marketaux_symbol=None,
        ),
    ]
    updates = []

    class FakeProvider:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def search_entities(self, company_name):
            if company_name == "Sample Company":
                return [
                    MarketauxEntity(
                        symbol="ONE.PA",
                        name="Sample Company",
                        type="equity",
                        country="France",
                    )
                ]
            return [MarketauxEntity(symbol="NOT-EXACT", name="Different Company")]

    monkeypatch.setattr(cli, "load_universe", lambda: universe)
    monkeypatch.setattr(cli, "MarketauxProvider", FakeProvider)
    monkeypatch.setattr(cli, "SYMBOL_REVIEW_PATH", tmp_path / "symbol_review.csv")
    monkeypatch.setattr(
        cli,
        "update_marketaux_symbols",
        lambda path, values, clear: updates.append((path, values, clear)),
    )

    result = runner.invoke(cli.app, ["resolve-symbols"])

    assert result.exit_code == 0
    assert updates == [(cli.UNIVERSE_PATH, {"ONE.PA": "ONE.PA"}, set())]
    assert "Unresolved Company (TWO.PA)" in result.output


def test_resolve_symbols_writes_uncertain_candidates_to_review_csv(monkeypatch, tmp_path):
    stock = SimpleNamespace(
        ticker="ONE.PA",
        name="Sample Company",
        aliases=[],
        isin="FR0000000001",
        marketaux_symbol=None,
    )

    class FakeProvider:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def search_entities(self, company_name):
            return [
                MarketauxEntity(
                    symbol="OTHER.PA",
                    name="Sample Company",
                    type="equity",
                    country="France",
                )
            ]

    review_path = tmp_path / "symbol_review.csv"
    monkeypatch.setattr(cli, "load_universe", lambda: [stock])
    monkeypatch.setattr(cli, "MarketauxProvider", FakeProvider)
    monkeypatch.setattr(cli, "SYMBOL_REVIEW_PATH", review_path)
    monkeypatch.setattr(cli, "update_marketaux_symbols", lambda *args: None)

    result = runner.invoke(cli.app, ["resolve-symbols"])

    assert result.exit_code == 0
    assert "OTHER.PA" in review_path.read_text(encoding="utf-8")
    assert "Candidate symbol differs from the universe ticker" in review_path.read_text(
        encoding="utf-8"
    )


def test_match_marketaux_symbol_requires_french_equity_and_local_ticker_isin_match():
    stock = cli.Stock(
        ticker="AIR.PA",
        name="Airbus",
        isin="NL0000235190",
        sector="Industrials",
    )
    candidates = [
        MarketauxEntity(
            symbol="AIR.DU",
            name="Airbus",
            type="equity",
            country="Germany",
        ),
        MarketauxEntity(
            symbol="AIR.PA",
            name="Airbus SE",
            type="equity",
            country="France",
            isin="NL0000235190",
        ),
    ]

    assert cli._match_marketaux_symbol(stock, candidates) == "AIR.PA"


def test_match_marketaux_symbol_rejects_candidate_with_mismatched_isin():
    stock = cli.Stock(
        ticker="AIR.PA",
        name="Airbus",
        isin="NL0000235190",
        sector="Industrials",
    )

    assert (
        cli._match_marketaux_symbol(
            stock,
            [
                MarketauxEntity(
                    symbol="AIR.PA",
                    name="Airbus",
                    type="equity",
                    country="France",
                    isin="FR0000000000",
                )
            ],
        )
        is None
    )


def test_match_marketaux_symbol_prefers_exact_universe_ticker_when_candidates_are_ambiguous():
    stock = cli.Stock(
        ticker="ERF.PA",
        name="Eurofins Scientific",
        isin="FR0014000MR3",
        sector="Health Care",
    )
    candidates = [
        MarketauxEntity(
            symbol="ERFNV.PA",
            name="Eurofins Scientific SE",
            type="equity",
            country="France",
        ),
        MarketauxEntity(
            symbol="ERF.PA",
            name="Eurofins Scientific SE",
            type="equity",
            country="France",
            isin="FR0014000MR3",
        ),
    ]

    assert cli._match_marketaux_symbol(stock, candidates) == "ERF.PA"


def test_match_marketaux_symbol_does_not_match_company_name_inside_product_name():
    stock = cli.Stock(
        ticker="AC.PA",
        name="Accor",
        isin="FR0000120404",
        sector="Consumer Discretionary",
    )
    candidates = [
        MarketauxEntity(
            symbol="92SKC.PA",
            name="ACCOR 22SPLOPENC",
            type="equity",
            country="France",
        ),
        MarketauxEntity(
            symbol="61EVC.PA",
            name="ACCOR 28TCIOPENC",
            type="equity",
            country="France",
        ),
    ]

    assert cli._match_marketaux_symbol(stock, candidates) is None


def test_ingest_news_uses_resolved_marketaux_symbols(monkeypatch, tmp_path):
    calls = []
    stored = []

    class FakeProvider:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def fetch_news(self, query):
            calls.append(query)
            return SimpleNamespace(items=[], stopped_reason=None, quota_remaining=98)

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [
            SimpleNamespace(
                ticker="ONE.PA",
                name="One",
                marketaux_symbol="EXACT.ONE.PA",
            ),
            SimpleNamespace(
                ticker="TWO.PA",
                name="Two",
                marketaux_symbol="EXACT.TWO.PA",
            ),
        ],
    )
    monkeypatch.setattr(cli, "MarketauxProvider", FakeProvider)
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(
        cli,
        "upsert_news",
        lambda items, path: stored.append((items, path)) or 2,
    )

    result = runner.invoke(
        cli.app,
        ["ingest-news", "--provider", "marketaux", "--since", "2025-01-01"],
    )

    assert result.exit_code == 0
    assert len(calls) == 1
    assert calls[0].symbols == ["EXACT.ONE.PA", "EXACT.TWO.PA"]
    assert calls[0].published_after == date(2025, 1, 1)
    assert calls[0].language == "en"
    assert calls[0].limit == 25
    assert stored == [([], tmp_path / "news.parquet")]
    assert "Stored 2 unique news items" in result.output


def test_ingest_news_defaults_to_rss(monkeypatch, tmp_path):
    calls = []

    class FakeProvider:
        def __init__(self, stocks):
            calls.append(stocks)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def fetch_news(self, query):
            calls.append(query)
            return SimpleNamespace(items=[], stopped_reason=None, quota_remaining=None)

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA", marketaux_symbol=None)],
    )
    monkeypatch.setattr(cli, "RssProvider", FakeProvider)
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(cli, "upsert_news", lambda items, path: 0)

    result = runner.invoke(cli.app, ["ingest-news", "--since", "2025-01-01"])

    assert result.exit_code == 0
    assert calls[1].symbols == ["ONE.PA"]
    assert calls[1].published_after == date(2025, 1, 1)
    assert "Stored 0 unique news items" in result.output


def test_ingest_news_all_skips_marketaux_without_key(monkeypatch, tmp_path):
    class FakeRssProvider:
        def __init__(self, stocks):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def fetch_news(self, query):
            return SimpleNamespace(items=[], stopped_reason=None, quota_remaining=None)

    class MissingKeyProvider:
        def __init__(self):
            raise ValueError("Set MARKETAUX_API_KEY in the environment before using Marketaux")

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA", marketaux_symbol="ONE.PA")],
    )
    monkeypatch.setattr(cli, "RssProvider", FakeRssProvider)
    monkeypatch.setattr(cli, "MarketauxProvider", MissingKeyProvider)
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(cli, "upsert_news", lambda items, path: 0)

    result = runner.invoke(
        cli.app,
        ["ingest-news", "--provider", "all", "--since", "2025-01-01"],
    )

    assert result.exit_code == 0
    assert "Marketaux was skipped" in result.output


def test_validate_command_runs_news_checks_when_news_file_exists(monkeypatch, tmp_path):
    invalid_news = ValidationReport(
        issues=[
            {
                "code": "empty_news_title",
                "message": "Found 1 news items with an empty title",
                "severity": "error",
            }
        ]
    )
    news_path = tmp_path / "news.parquet"
    news_path.touch()
    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA")],
    )
    monkeypatch.setattr(cli, "read_prices", lambda path: pd.DataFrame())
    monkeypatch.setattr(
        cli,
        "validate_prices",
        lambda prices, tickers: ValidationReport(issues=[]),
    )
    monkeypatch.setattr(cli, "NEWS_PATH", news_path)
    monkeypatch.setattr(cli, "read_news", lambda path: pd.DataFrame())
    monkeypatch.setattr(cli, "validate_news", lambda news: invalid_news)

    result = runner.invoke(cli.app, ["validate"])

    assert result.exit_code == 1
    assert "ERROR: Found 1 news items with an empty title" in result.output
