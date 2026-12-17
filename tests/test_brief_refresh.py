from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from hashlib import sha256
from itertools import pairwise
from statistics import mean, stdev
from zoneinfo import ZoneInfo

import pandas as pd
import pymupdf
from fastapi.testclient import TestClient

from finagent.api.app import create_app
from finagent.api.service import RetrievalService
from finagent.assistant import GeneratedAnswer, Statement, TokenUsage, brief_evidence, brief_report
from finagent.brief_refresh import BriefRefresher
from finagent.brief_sources import BriefSourceRefresher
from finagent.filings.models import Filing, LicenseAttribution
from finagent.market.factor_storage import read_factor_prices, upsert_factor_prices
from finagent.moves import MarketMove, brief_focus_tickers
from finagent.news.base import NewsFetchResult, NewsItem
from finagent.news.coverage import record_news_coverage
from finagent.news.storage import upsert_news
from finagent.storage import read_prices, upsert_prices


def _row(day, close, ticker="MC.PA"):
    return {
        "ticker": ticker,
        "date": day,
        "open": close,
        "high": close,
        "low": close,
        "close": close,
        "volume": 100,
    }


class _Prices:
    def __init__(self, rows=None, error=None):
        self.rows = rows
        self.error = error
        self.calls = []

    def fetch_prices(
        self, tickers: Sequence[str], start: date, end: date | None = None
    ) -> pd.DataFrame:
        self.calls.append((tickers, start, end))
        if self.error:
            raise self.error
        return pd.DataFrame(
            self.rows, columns=["ticker", "date", "open", "high", "low", "close", "volume"]
        )


class _Sources:
    def __init__(self):
        self.calls = []

    def refresh(self, retrieval, tickers, target):
        self.calls.append((tickers, target))
        return retrieval, ["Sources partially unavailable."]


def test_company_history_backfills_missing_prices_without_overwriting(tmp_path):
    service = RetrievalService(root=tmp_path)
    path = tmp_path / "data" / "parquet" / "prices.parquet"
    upsert_prices(pd.DataFrame([_row("2026-12-09", 100)]), path)
    provider = _Prices(
        [
            _row("2025-12-09", 80),
            _row("2026-12-09", 999),
            _row("2026-12-10", 120),
        ]
    )
    app = create_app(root=tmp_path, service=service)
    app.state.company_price_refresher = BriefRefresher(provider, _Sources())
    client = TestClient(app)
    result = client.get(
        "/assistant/price-history", params={"ticker": "MC.PA", "as_of": "2026-12-09"}
    ).json()
    assert result["start"] == "2025-12-09"
    assert result["history"] == [
        {"date": "2025-12-09", "close": 80},
        {"date": "2026-12-09", "close": 100},
    ]
    assert result["change"] == 25
    assert any("incomplete" in warning for warning in result["warnings"])
    assert provider.calls == [(["MC.PA"], date(2025, 12, 9), date(2026, 12, 10))]
    assert (
        read_prices(path)
        .loc[lambda frame: frame["date"].astype(str).eq("2026-12-09"), "close"]
        .iloc[0]
        == 100
    )
    client.get("/assistant/price-history", params={"ticker": "MC.PA", "as_of": "2026-12-09"})
    assert len(provider.calls) == 1
    assert (
        client.get(
            "/assistant/price-history", params={"ticker": "INVALID", "as_of": "2026-12-09"}
        ).status_code
        == 422
    )


def test_company_history_reports_refresh_errors_and_keeps_stored_prices(tmp_path):
    service = RetrievalService(root=tmp_path)
    path = tmp_path / "data" / "parquet" / "prices.parquet"
    upsert_prices(pd.DataFrame([_row("2026-12-08", 100)]), path)
    app = create_app(root=tmp_path, service=service)
    app.state.company_price_refresher = BriefRefresher(
        _Prices(error=OSError("offline")), _Sources()
    )
    result = (
        TestClient(app)
        .get("/assistant/price-history", params={"ticker": "MC.PA", "as_of": "2026-12-09"})
        .json()
    )
    assert result["history"] == [{"date": "2026-12-08", "close": 100}]
    assert any("offline" in warning for warning in result["warnings"])


def test_company_history_uses_closed_sessions_and_skips_complete_history(tmp_path):
    start = date(2025, 12, 10)
    target = date(2026, 12, 10)
    provider = _Prices([_row("2026-12-09", 101), _row("2026-12-10", 102)])
    refresher = BriefRefresher(provider, _Sources())
    now = datetime(2026, 12, 10, 10, tzinfo=ZoneInfo("Europe/Paris"))
    refresher.refresh_company_prices(tmp_path, "MC.PA", target, now=now)
    assert provider.calls == [(["MC.PA"], start, target)]
    stored = read_prices(tmp_path / "data" / "parquet" / "prices.parquet")
    assert stored["date"].astype(str).tolist() == ["2026-12-09"]

    complete_root = tmp_path / "complete"
    business_days = pd.bdate_range(start, target - timedelta(days=1))
    upsert_prices(
        pd.DataFrame([_row(day.date().isoformat(), 100) for day in business_days]),
        complete_root / "data" / "parquet" / "prices.parquet",
    )
    assert refresher.refresh_company_prices(complete_root, "MC.PA", target, now=now) == []
    assert len(provider.calls) == 1


def test_brief_chart_includes_all_comparable_stock_changes(tmp_path):
    service = RetrievalService(root=tmp_path)
    tickers = list(service.stocks)[:6]
    changes = [1, -6, 3, -4, 5, 2]
    rows = []
    for ticker, change in zip(tickers, changes, strict=True):
        rows.extend([_row("2026-12-10", 100, ticker), _row("2026-12-11", 100 + change, ticker)])
    upsert_prices(pd.DataFrame(rows), tmp_path / "data" / "parquet" / "prices.parquet")
    evidence, _ = brief_evidence(service, date(2026, 12, 11))
    report = brief_report(service, date(2026, 12, 11), evidence)
    assert [item.ticker for item in report.movers] == [
        tickers[1],
        tickers[4],
        tickers[3],
        tickers[2],
        tickers[5],
        tickers[0],
    ]
    assert all(
        any(source.id == item.price_evidence_id for source in evidence) for item in report.movers
    )


def test_factor_refresh_backfills_without_overwriting_and_retries_are_throttled(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"]}
    target = date(2026, 12, 14)
    factor_path = tmp_path / "data" / "parquet" / "factor_prices.parquet"
    upsert_factor_prices(
        pd.DataFrame([_row("2026-12-11", 100, "cac40")]).rename(columns={"ticker": "factor"}),
        factor_path,
    )
    stock_provider = _Prices([_row("2026-12-11", 100), _row("2026-12-14", 101)])
    factor_provider = _Prices(
        [
            _row("2026-12-11", 999, "^FCHI"),
            _row("2026-12-14", 102, "^FCHI"),
            _row("2026-12-14", 20, "^VIX"),
            _row("2026-12-15", 103, "^FCHI"),
            _row("2026-12-14", 100, "UNKNOWN"),
        ]
    )
    refresher = BriefRefresher(stock_provider, _Sources(), factor_prices=factor_provider)
    effective, _, warnings = refresher.prepare(
        service, target, now=datetime(2026, 12, 15, tzinfo=UTC)
    )
    assert effective == target
    assert set(factor_provider.calls[0][0]) == {"^FCHI", "^VIX", "BZ=F", "EURUSD=X"}
    assert factor_provider.calls[0][1:] == (date(2025, 12, 7), date(2026, 12, 15))
    stored = read_factor_prices(factor_path)
    assert stored.loc[stored["factor"].eq("cac40"), "close"].tolist() == [100, 102]
    assert set(stored["factor"]) == {"cac40", "vix"}
    assert any("Discarded 2 invalid factor" in warning for warning in warnings)
    refresher.prepare(service, target, now=datetime(2026, 12, 15, tzinfo=UTC))
    assert len(factor_provider.calls) == 1


def test_factor_refresh_failure_preserves_existing_data_and_reports_error(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"]}
    factor_path = tmp_path / "data" / "parquet" / "factor_prices.parquet"
    upsert_factor_prices(
        pd.DataFrame([_row("2026-12-11", 100, "cac40")]).rename(columns={"ticker": "factor"}),
        factor_path,
    )
    provider = _Prices(error=OSError("offline"))
    refresher = BriefRefresher(
        _Prices([_row("2026-12-11", 100), _row("2026-12-14", 101)]),
        _Sources(),
        factor_prices=provider,
    )
    target = date(2026, 12, 14)
    _, _, warnings = refresher.prepare(service, target, now=datetime(2026, 12, 15, tzinfo=UTC))
    assert any("Market indicator refresh failed: offline" in warning for warning in warnings)
    assert read_factor_prices(factor_path)["close"].tolist() == [100]
    _, _, repeated = refresher.prepare(service, target, now=datetime(2026, 12, 15, tzinfo=UTC))
    assert len(provider.calls) == 1
    assert any("Market indicator refresh failed: offline" in warning for warning in repeated)


def test_current_day_non_cac_factors_exclude_potentially_open_sessions(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"]}
    today = datetime.now(ZoneInfo("Europe/Paris")).date()
    yesterday = today - timedelta(days=1)
    stock_provider = _Prices([_row(str(yesterday), 100), _row(str(today), 101)])
    factor_provider = _Prices(
        [
            _row(str(yesterday), 19, "^VIX"),
            _row(str(today), 21, "^VIX"),
            _row(str(today), 7500, "^FCHI"),
        ]
    )
    refresher = BriefRefresher(stock_provider, _Sources(), factor_prices=factor_provider)
    _, _, _ = refresher.prepare(
        service,
        today,
        now=datetime.combine(today, datetime.min.time(), ZoneInfo("Europe/Paris")).replace(hour=18),
    )
    stored = read_factor_prices(tmp_path / "data" / "parquet" / "factor_prices.parquet")
    assert stored.loc[stored["factor"].eq("vix"), "close"].tolist() == [19]
    assert stored.loc[stored["factor"].eq("cac40"), "close"].tolist() == [7500]
    upsert_factor_prices(
        pd.DataFrame([_row(str(today), 21, "vix")]).rename(columns={"ticker": "factor"}),
        tmp_path / "data" / "parquet" / "factor_prices.parquet",
    )
    evidence, warnings = brief_evidence(service, today)
    report = brief_report(service, today, evidence)
    vix = next(factor for factor in report.factors if factor.factor == "vix")
    assert vix.as_of == yesterday and vix.close == 19
    assert any("sessions may still be open" in warning for warning in warnings)


def test_brief_exposes_cited_factors_and_a_rolling_year_without_future_prices(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"]}
    target = date(2026, 12, 14)
    upsert_prices(
        pd.DataFrame([_row("2026-12-11", 100), _row("2026-12-14", 101)]),
        tmp_path / "data" / "parquet" / "prices.parquet",
    )
    close = 100.0
    factor_rows = []
    for day in range(-370, 2):
        close *= 1 + (0.01 if day % 2 else -0.005)
        factor_rows.append(_row((target + timedelta(days=day)).isoformat(), close, "cac40"))
    factor_rows.extend(
        [
            _row("2026-12-13", 1.05, "eur_usd"),
            _row("2026-12-14", 20, "vix"),
        ]
    )
    upsert_factor_prices(
        pd.DataFrame(factor_rows).rename(columns={"ticker": "factor"}),
        tmp_path / "data" / "parquet" / "factor_prices.parquet",
    )
    evidence, warnings = brief_evidence(service, target)
    report = brief_report(service, target, evidence)
    factors = {factor.factor: factor for factor in report.factors}
    index = factors["cac40"]
    assert index.as_of == target and index.change is not None and index.z_score is not None
    assert index.close == factor_rows[-4]["close"]
    closes = [row["close"] for row in factor_rows[-65:-3]]
    returns = [(current / previous - 1) * 100 for previous, current in pairwise(closes)]
    expected_z = (returns[-1] - mean(returns[-61:-1])) / stdev(returns[-61:-1])
    assert abs(index.z_score - expected_z) < 1e-10
    assert index.evidence_id in {item.id for item in evidence if item.kind == "factor"}
    assert report.cac40_history_start == date(2025, 12, 14)
    assert report.cac40_history[0].date == date(2025, 12, 14)
    assert report.cac40_history[-1].date == target
    assert len(report.cac40_history) == 366
    assert factors["eur_usd"].as_of == target - timedelta(days=1)
    assert factors["brent"].close is None and factors["brent"].evidence_id is None
    assert factors["vix"].close == 20 and factors["vix"].change is None
    assert any("not 2026-12-14" in warning for warning in warnings)
    assert any("Brent" in warning and "No " in warning for warning in warnings)

    class Prepared:
        def prepare(self, retrieval, requested):
            return requested, retrieval, []

    class Capture:
        def generate(self, question, evidence):
            self.question = question
            self.evidence = evidence
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[Statement(text="Fixture summary", source_ids=[evidence[0].id])],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                None,
            )

    app = create_app(root=tmp_path, service=service)
    app.state.brief_refresher = Prepared()
    capture = Capture()
    app.state.answer_provider = capture
    result = TestClient(app).post("/assistant/brief", json={"date": str(target), "generate": True})
    assert result.status_code == 200
    assert {item.ticker for item in capture.evidence if item.kind == "factor"} == {
        "^FCHI",
        "^VIX",
        "EURUSD=X",
    }
    assert "CAC 40 index, VIX, EUR/USD and Brent" in capture.question
    assert len(result.json()["brief"]["cac40_history"]) == 366


def test_brief_news_includes_all_relevant_daily_and_focused_weekly_items(tmp_path):
    service = RetrievalService(root=tmp_path)
    tickers = ["MC.PA", "AI.PA", "SAN.PA", "AIR.PA", "OR.PA", "BNP.PA"]
    service.stocks = {ticker: service.stocks[ticker] for ticker in tickers}
    rows = []
    for index, ticker in enumerate(tickers):
        rows.extend(
            [
                _row("2026-12-13", 100, ticker),
                _row("2026-12-14", 110 - index, ticker),
            ]
        )
    upsert_prices(pd.DataFrame(rows), tmp_path / "data" / "parquet" / "prices.parquet")

    def news(identifier, title, timestamp, tickers=None):
        return NewsItem(
            uuid=identifier,
            title=title,
            description="A public summary.",
            url=f"https://example.test/{identifier}",
            source="Fixture",
            language="en",
            published_at=datetime.fromisoformat(timestamp),
            tickers=tickers or [],
        )

    items = [
        news(f"daily-{index}", f"LVMH daily update {index}", f"2026-12-14T{index:02}:00:00+00:00")
        for index in range(8)
    ]
    items.extend(
        [
            news("shared", "LVMH and Air Liquide update", "2026-12-08T12:00:00+00:00"),
            news("history-1", "LVMH weekly update 1", "2026-12-09T12:00:00+00:00"),
            news("history-2", "LVMH weekly update 2", "2026-12-10T12:00:00+00:00"),
            news("history-3", "LVMH weekly update 3", "2026-12-11T12:00:00+00:00"),
            news("old-focus", "LVMH older update", "2026-12-07T12:00:00+00:00"),
            news("old-other", "BNP Paribas older update", "2026-12-13T12:00:00+00:00"),
            news("puma", "Puma announces results", "2026-12-14T12:00:00+00:00"),
            news("ecb", "ECB announces policy rate", "2026-12-14T13:00:00+00:00"),
            news("bund", "German bund yields rise", "2026-12-14T14:00:00+00:00"),
            news("boundary", "LVMH Paris midnight story", "2026-12-13T23:30:00+00:00"),
            news("future", "LVMH future story", "2026-12-14T23:30:00+00:00"),
        ]
    )
    upsert_news(items, tmp_path / "data" / "parquet" / "news.parquet")

    evidence, warnings = brief_evidence(service, date(2026, 12, 14))
    news_evidence = [item for item in evidence if item.kind == "news"]
    titles = [item.title for item in news_evidence]
    assert len(titles) == 15
    assert all(f"LVMH daily update {index}" in titles for index in range(8))
    assert all(f"LVMH weekly update {index}" in titles for index in range(1, 4))
    assert {"ECB announces policy rate", "German bund yields rise"} <= set(titles)
    assert "LVMH Paris midnight story" in titles
    assert not {
        "Puma announces results",
        "BNP Paribas older update",
        "LVMH older update",
        "LVMH future story",
    } & set(titles)
    shared = next(item for item in news_evidence if item.title == "LVMH and Air Liquide update")
    assert shared.related_tickers == ["MC.PA", "AI.PA"]
    assert shared.metadata_only is True
    assert shared.source_name == "Fixture"
    assert sum(item.title == shared.title for item in news_evidence) == 1
    report = brief_report(service, date(2026, 12, 14), evidence)
    assert all(shared.id in item.related_evidence_ids for item in report.movers[:2])
    assert shared.id not in report.market_news_ids
    assert len(report.market_news_ids) == 11
    assert any("automatic rules" in warning for warning in warnings)

    class Prepared:
        def prepare(self, retrieval, requested):
            return requested, retrieval, []

    class Capture:
        def __init__(self):
            self.news_batches = []

        def generate(self, question, evidence):
            if evidence[0].kind == "news":
                self.news_batches.append(evidence)
            else:
                self.question = question
                self.evidence = evidence
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[
                        Statement(text="Fixture summary", source_ids=[item.id])
                        for item in (evidence if evidence[0].kind == "news" else evidence[:1])
                    ],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                None,
            )

    app = create_app(root=tmp_path, service=service)
    app.state.brief_refresher = Prepared()
    capture = Capture()
    app.state.answer_provider = capture
    response = TestClient(app).post(
        "/assistant/brief", json={"date": "2026-12-14", "generate": True}
    )
    assert response.status_code == 200
    assert [item.title for item in capture.evidence if item.kind == "news"] == titles
    assert "do not discuss non-CAC 40 companies" in capture.question
    assert "seven-day window" in capture.question
    assert [len(batch) for batch in capture.news_batches] == [8, 3]
    assert {item.id for batch in capture.news_batches for item in batch} == set(
        report.market_news_ids
    )
    assert {
        source_id
        for statement in response.json()["news_statements"]
        for source_id in statement["source_ids"]
    } == set(report.market_news_ids)
    assert response.json()["usage"] == {"input_tokens": 30, "output_tokens": 15}


def test_brief_reports_missing_daily_news_even_when_weekly_news_exists(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"]}
    upsert_prices(
        pd.DataFrame([_row("2026-12-08", 100), _row("2026-12-09", 105)]),
        tmp_path / "data" / "parquet" / "prices.parquet",
    )
    upsert_news(
        [
            NewsItem(
                uuid="previous",
                title="LVMH announces results",
                url="https://example.test/previous",
                source="Fixture",
                language="en",
                published_at=datetime(2026, 12, 8, 12, tzinfo=UTC),
            )
        ],
        tmp_path / "data" / "parquet" / "news.parquet",
    )
    evidence, warnings = brief_evidence(service, date(2026, 12, 9))
    assert any(item.kind == "news" for item in evidence)
    assert not brief_report(service, date(2026, 12, 9), evidence).market_news_ids
    assert any("No relevant report-day news" in warning for warning in warnings)


def test_focus_includes_only_strictly_unusual_z_scores_beyond_biggest_moves():
    def move(ticker, change, z_score):
        return MarketMove(
            asset=ticker,
            asset_type="stock",
            date=date(2026, 12, 14),
            close=100,
            previous_close=100,
            change=change,
            change_unit="percent",
            z_score=z_score,
        )

    moves = [move(f"top-{index}", 10 - index, 0) for index in range(5)]
    moves.extend(
        [
            move("positive", 1, 2.001),
            move("negative", -1, -3),
            move("boundary", 0.5, 2),
            move("missing", 0.4, None),
        ]
    )
    focus = brief_focus_tickers(moves)
    assert focus == ["top-0", "top-1", "top-2", "top-3", "top-4", "negative", "positive"]


def test_refresh_backfills_history_and_fetches_sources_for_unusual_small_move(tmp_path):
    service = RetrievalService(root=tmp_path)
    tickers = list(service.stocks)[:6]
    service.stocks = {ticker: service.stocks[ticker] for ticker in tickers}
    start = date(2026, 9, 1)
    target = start + timedelta(days=61)
    rows = []
    for index, ticker in enumerate(tickers):
        close = 100.0
        volatility = 0.001 if index == 5 else 0.05
        for day in range(62):
            if day:
                change = (
                    ((-1 if day % 2 == 0 else 1) * volatility)
                    if day < 61
                    else (0.01 if index == 5 else (index + 2) / 100)
                )
                close *= 1 + change
            rows.append(_row((start + timedelta(days=day)).isoformat(), close, ticker))
    path = tmp_path / "data" / "parquet" / "prices.parquet"
    upsert_prices(
        pd.DataFrame(
            [row for row in rows if row["date"] >= (target - timedelta(days=1)).isoformat()]
        ),
        path,
    )
    provider, sources = _Prices(rows), _Sources()
    effective, _, _ = BriefRefresher(provider, sources).prepare(
        service, target, now=datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert effective == target
    assert provider.calls[0][1] <= start
    assert tickers[5] in sources.calls[0][0]
    stock = service.stocks[tickers[5]]
    upsert_news(
        [
            NewsItem(
                uuid="unusual-earlier",
                title=f"{stock.name} publishes an update",
                url="https://example.test/unusual",
                source="Fixture",
                language="en",
                published_at=datetime.combine(target - timedelta(days=6), datetime.min.time(), UTC),
                tickers=[stock.ticker],
            )
        ],
        tmp_path / "data" / "parquet" / "news.parquet",
    )
    evidence, _ = brief_evidence(service, target)
    report = brief_report(service, target, evidence)
    unusual = next(item for item in report.movers if item.ticker == tickers[5])
    assert unusual.z_score is not None and unusual.z_score > 2
    assert unusual.is_focus
    price = next(item for item in evidence if item.id == unusual.price_evidence_id)
    assert "Absolute z-score exceeds 2: yes" in price.text
    assert "EUR" in price.text
    assert any(item.title == f"{stock.name} publishes an update" for item in evidence)

    class Prepared:
        def prepare(self, retrieval, requested):
            return target, retrieval, []

    class Capture:
        def generate(self, question, evidence):
            self.question = question
            self.evidence = evidence
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[Statement(text="Fixture summary", source_ids=[evidence[0].id])],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                None,
            )

    app = create_app(root=tmp_path, service=service)
    app.state.brief_refresher = Prepared()
    capture = Capture()
    app.state.answer_provider = capture
    response = TestClient(app).post(
        "/assistant/brief", json={"date": target.isoformat(), "generate": True}
    )
    assert response.status_code == 200 and response.json()["status"] == "generated"
    assert len([item for item in capture.evidence if item.kind == "price"]) == 6
    assert any(
        item.ticker == tickers[5] and "exceeds 2: yes" in item.text for item in capture.evidence
    )
    assert "z-score above 2" in capture.question


def test_refresh_filters_future_and_invalid_rows_and_preserves_existing_prices(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"], "AI.PA": service.stocks["AI.PA"]}
    path = tmp_path / "data" / "parquet" / "prices.parquet"
    upsert_prices(pd.DataFrame([_row("2026-12-10", 90), _row("2026-12-11", 100)]), path)
    provider = _Prices(
        [
            _row("2026-12-10", 1),
            _row("2026-12-11", 1),
            _row("2026-12-14", 110),
            _row("2026-12-15", 120),
            _row("bad-date", 10, "AI.PA"),
        ]
    )
    sources = _Sources()
    refresher = BriefRefresher(provider, sources)
    now = datetime(2026, 12, 15, 16, 0, tzinfo=UTC)
    effective, _, warnings = refresher.prepare(service, date(2026, 12, 15), now=now)

    assert effective == date(2026, 12, 14)
    assert provider.calls[0][2] == date(2026, 12, 15)
    assert sources.calls == [(["MC.PA"], date(2026, 12, 14))]
    assert any("Discarded 2" in warning for warning in warnings)
    assert any("1 of 2" in warning for warning in warnings)
    assert "Sources partially unavailable." in warnings
    prices = read_prices(path)
    assert prices["close"].tolist() == [90, 100, 110]
    assert date(2026, 12, 15) not in set(prices["date"])

    _, _, cached_warnings = refresher.prepare(service, date(2026, 12, 15), now=now)
    assert len(provider.calls) == 1
    assert any("Discarded 2" in warning for warning in cached_warnings)


def test_weekend_fallback_is_not_after_requested_date(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"]}
    provider = _Prices([_row("2026-12-10", 100), _row("2026-12-11", 105)])
    sources = _Sources()
    effective, _, warnings = BriefRefresher(provider, sources).prepare(
        service, date(2026, 12, 13), now=datetime(2026, 12, 16, tzinfo=UTC)
    )
    assert effective == date(2026, 12, 11)
    assert any("2026-12-11" in warning for warning in warnings)
    assert sources.calls == [(["MC.PA"], date(2026, 12, 11))]


def test_price_failure_without_comparable_history_does_not_refresh_sources(tmp_path):
    service = RetrievalService(root=tmp_path)
    sources = _Sources()
    effective, _, warnings = BriefRefresher(_Prices(error=OSError("offline")), sources).prepare(
        service, date(2026, 12, 13), now=datetime(2026, 12, 16, tzinfo=UTC)
    )
    assert effective is None
    assert any("offline" in warning for warning in warnings)
    assert not sources.calls


def test_zero_volatility_does_not_trigger_repeated_history_downloads(tmp_path):
    service = RetrievalService(root=tmp_path)
    service.stocks = {"MC.PA": service.stocks["MC.PA"]}
    start = date(2026, 9, 1)
    target = start + timedelta(days=61)
    rows = [
        _row((start + timedelta(days=day)).isoformat(), 101 if day == 61 else 100)
        for day in range(62)
    ]
    upsert_prices(pd.DataFrame(rows), tmp_path / "data" / "parquet" / "prices.parquet")
    provider = _Prices(error=AssertionError("History should not be downloaded"))
    _, _, warnings = BriefRefresher(provider, _Sources()).prepare(
        service, target, now=datetime(2026, 12, 1, tzinfo=UTC)
    )
    assert not provider.calls
    assert any("Z-scores unavailable" in warning for warning in warnings)


def test_source_refresh_indexes_multi_ticker_news_and_warns_about_filing_failure(
    tmp_path, monkeypatch
):
    service = RetrievalService(root=tmp_path)
    for ticker in ("AI.PA", "MC.PA"):
        service.stocks[ticker] = service.stocks[ticker].model_copy(
            update={"filings_coverage": "amf_verified"}
        )
    calls = []
    rss_stocks = []

    class FakeRss:
        def __init__(self, **kwargs):
            rss_stocks.extend(stock.ticker for stock in kwargs["stocks"])

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def fetch_news(self, query, *, force, until, all_items):
            assert force is True
            assert all_items
            calls.append(("news", query.published_after, until, query.symbols))
            return NewsFetchResult(
                items=[
                    NewsItem(
                        uuid="news-one",
                        title="Air Liquide and LVMH publish joint research",
                        description="A research collaboration.",
                        url="https://example.test/article",
                        source="Example",
                        language="en",
                        published_at=datetime(2026, 12, 14, 12, tzinfo=UTC),
                        date_estimated=True,
                        tickers=["AI.PA", "MC.PA"],
                    ),
                    NewsItem(
                        uuid="market-news",
                        title="Sanofi publishes results",
                        description="A broader market story.",
                        url="https://example.test/other",
                        source="Example",
                        language="en",
                        published_at=datetime(2026, 12, 14, 11, tzinfo=UTC),
                        tickers=["SAN.PA"],
                    ),
                ]
            )

    class FailedFilings:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_filings(self, isins, since, *, until):
            calls.append(("filings", since, until, isins))
            raise RuntimeError("AMF offline")

    monkeypatch.setattr("finagent.brief_sources.RssProvider", FakeRss)
    monkeypatch.setattr("finagent.brief_sources.InfoFinanciereProvider", FailedFilings)
    updated, warnings = BriefSourceRefresher().refresh(
        service, ["AI.PA", "MC.PA"], date(2026, 12, 14)
    )
    assert calls[0][1:3] == (date(2026, 12, 8), date(2026, 12, 14))
    assert calls[1][1:3] == (date(2026, 12, 8), date(2026, 12, 14))
    assert "SAN.PA" in rss_stocks
    assert calls[0][3] == ["AI.PA", "MC.PA"]
    assert any("AMF offline" in warning for warning in warnings)
    assert set(updated.sources["ticker"]) == {"AI.PA", "MC.PA", "SAN.PA"}
    upsert_prices(
        pd.DataFrame([_row("2026-12-11", 100, "AI.PA"), _row("2026-12-14", 105, "AI.PA")]),
        tmp_path / "data" / "parquet" / "prices.parquet",
    )
    evidence, _ = brief_evidence(updated, date(2026, 12, 14))
    related = [item for item in evidence if item.kind == "news" and item.ticker == "AI.PA"]
    assert len(related) == 1
    assert related[0].date_estimated is True
    for ticker in ("AI.PA", "MC.PA"):
        results = updated.search(
            query="collaboration",
            ticker=ticker,
            doc_type=None,
            as_of=date(2026, 12, 14),
            mode="bm25",
            k=5,
        )
        assert len(results.results) == 1
    _, warnings_again = BriefSourceRefresher().refresh(
        updated, ["AI.PA", "MC.PA"], date(2026, 12, 14)
    )
    assert any("AMF offline" in warning for warning in warnings_again)
    assert len(pd.read_parquet(updated.sources_path)) == 3


def test_full_news_coverage_skips_live_rss_refresh(tmp_path, monkeypatch):
    service = RetrievalService(root=tmp_path)
    target = date(2026, 12, 15)
    record_news_coverage(
        tmp_path / "data" / "state" / "news-coverage.sqlite3",
        target,
        "full",
        ingested_at=datetime(2026, 12, 15, 23, 30, tzinfo=UTC),
        successful_sources=["les_echos_finance_marches"],
    )

    class UnexpectedRss:
        def __init__(self, **kwargs):
            raise AssertionError("Live RSS refresh should be skipped for full coverage")

    monkeypatch.setattr("finagent.brief_sources.RssProvider", UnexpectedRss)
    BriefSourceRefresher().refresh(service, ["AI.PA", "MC.PA"], target)


def test_rss_refresh_requests_every_focused_company(tmp_path, monkeypatch):
    service = RetrievalService(root=tmp_path)
    stocks = list(service.stocks.values())
    tickers = [stock.ticker for stock in stocks[:8]]
    config = {}

    class FakeRss:
        def __init__(self, **kwargs):
            config.update(kwargs)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def fetch_news(self, query, *, force, until, all_items):
            assert force is True
            assert all_items
            assert query.symbols == tickers
            return NewsFetchResult(items=[])

    monkeypatch.setattr("finagent.brief_sources.RssProvider", FakeRss)
    warnings = []
    BriefSourceRefresher()._news(
        tmp_path, stocks, tickers, date(2026, 12, 8), date(2026, 12, 14), warnings
    )
    assert config["max_google_companies"] == len(tickers)
    assert any("no news" in warning for warning in warnings)


def test_filing_refresh_caps_downloads_and_keeps_other_filings_after_failure(tmp_path, monkeypatch):
    service = RetrievalService(root=tmp_path)
    stock = service.stocks["AI.PA"].model_copy(update={"filings_coverage": "amf_verified"})
    pdf = tmp_path / "report.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Air Liquide results and financial performance.")
        document.save(pdf)
    content_hash = sha256(pdf.read_bytes()).hexdigest()
    filings = [
        Filing(
            filing_id=f"AMF:{index}",
            record_id=str(index),
            dissemination_code="AMF",
            uin=str(index),
            issuer_name=stock.name,
            isin=stock.isin,
            ticker=stock.ticker,
            doc_type="results_release",
            title="Results",
            published_at=datetime(2026, 12, 14, index, tzinfo=UTC),
            fetched_at=datetime(2026, 12, 15, tzinfo=UTC),
            metadata_url="https://example.test/metadata",
            attachment_url="https://example.test/report.pdf",
            attachment_filename="report.pdf",
            raw_path=pdf,
            content_hash=content_hash,
            license_attribution=LicenseAttribution(
                dataset="AMF",
                download_url="https://example.test/report.pdf",
                filename="report.pdf",
                file_date=date(2026, 12, 14),
            ),
        )
        for index in range(6)
    ]
    downloads = []

    class FakeFilings:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_filings(self, isins, since, *, until):
            assert (isins, since, until) == ([stock.isin], date(2026, 12, 8), date(2026, 12, 14))
            return filings

        def download(self, filing):
            downloads.append(filing.filing_id)
            if filing.filing_id == "AMF:5":
                raise OSError("attachment offline")
            return filing

    monkeypatch.setattr("finagent.brief_sources.InfoFinanciereProvider", FakeFilings)
    warnings = []
    selected = BriefSourceRefresher()._filings(
        tmp_path, [stock], date(2026, 12, 8), date(2026, 12, 14), warnings
    )
    assert len(downloads) == 5
    assert selected == {"AMF:1", "AMF:2", "AMF:3", "AMF:4"}
    assert any("attachment offline" in warning for warning in warnings)
    assert any("Deferred 1" in warning for warning in warnings)
    assert (
        set(pd.read_parquet(tmp_path / "data" / "parquet" / "filings.parquet")["filing_id"])
        == selected
    )
