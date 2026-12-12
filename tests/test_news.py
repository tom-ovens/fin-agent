import json
import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pandas as pd
import pytest

from finagent.news.base import MarketauxEntity, NewsItem, NewsQuery
from finagent.news.marketaux import (
    MAX_DAILY_REQUESTS,
    MarketauxProvider,
)
from finagent.news.storage import (
    normalize_news_title_hash,
    normalize_news_url,
    read_news,
    upsert_news,
)
from finagent.validation import news_coverage_report, validate_news

FIXTURES_PATH = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES_PATH / name).read_text(encoding="utf-8"))


def test_marketaux_provider_parses_recorded_news_response_and_saves_raw_json(tmp_path):
    payload = load_fixture("marketaux_news.json")

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/news/all"
        assert request.url.params["api_token"] == "test-key"
        assert request.url.params["symbols"] == "SAMP.XPAR"
        assert request.url.params["language"] == "en"
        assert request.url.params["published_after"] == "2025-01-01"
        assert request.url.params["limit"] == "3"
        assert request.url.params["page"] == "1"
        return httpx.Response(200, json=payload)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    with MarketauxProvider(
        "test-key",
        client=client,
        raw_directory=tmp_path / "raw",
        request_ledger_path=tmp_path / "usage.sqlite3",
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                symbols=["SAMP.XPAR"],
                published_after=date(2025, 1, 1),
                language="en",
                limit=3,
            )
        )

    assert result.stopped_reason is None
    assert len(result.items) == 1
    article = result.items[0]
    assert article.uuid == "article-001"
    assert article.entities[0].sentiment_score == 0.42
    assert article.fetched_at.tzinfo == UTC
    raw_files = list((tmp_path / "raw").glob("*.json"))
    assert len(raw_files) == 1
    assert json.loads(raw_files[0].read_text(encoding="utf-8")) == payload


def test_marketaux_provider_fetches_unfiltered_news_when_no_symbols_are_requested(tmp_path):
    payload = load_fixture("marketaux_news.json")
    payload["data"][0]["entities"] = []

    def respond(request: httpx.Request) -> httpx.Response:
        assert "symbols" not in request.url.params
        return httpx.Response(200, json=payload)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    with MarketauxProvider(
        "test-key",
        client=client,
        raw_directory=tmp_path / "raw",
        request_ledger_path=tmp_path / "usage.sqlite3",
    ) as provider:
        result = provider.fetch_news(NewsQuery(published_after=date(2025, 1, 1)))

    assert len(result.items) == 1
    assert result.items[0].entities == []


def test_marketaux_entity_search_preserves_provider_symbol(tmp_path):
    payload = load_fixture("marketaux_entities.json")
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=payload)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    with MarketauxProvider(
        "test-key",
        client=client,
        raw_directory=tmp_path / "raw",
        request_ledger_path=tmp_path / "usage.sqlite3",
    ) as provider:
        entities = provider.search_entities("Sample Company")

    assert entities == [
        MarketauxEntity(
            symbol="SAMP.XPAR",
            name="Sample Company",
            type="equity",
            exchange="XPAR",
            exchange_long="Euronext Paris",
            country="France",
        )
    ]
    assert requests[0].url.params["country"] == "fr"


def test_marketaux_retries_server_errors_with_backoff(tmp_path):
    payload = load_fixture("marketaux_news.json")
    requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            return httpx.Response(503)
        return httpx.Response(200, json=payload)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    with MarketauxProvider(
        "test-key",
        client=client,
        raw_directory=tmp_path / "raw",
        request_ledger_path=tmp_path / "usage.sqlite3",
        max_attempts=2,
        retry_delay_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(symbols=["SAMP.XPAR"], published_after=date(2025, 1, 1))
        )

    assert requests == 2
    assert len(result.items) == 1


@pytest.mark.parametrize("status_code", [402, 429])
def test_marketaux_quota_responses_stop_pagination_and_keep_partial_news(tmp_path, status_code):
    payload = load_fixture("marketaux_news.json")
    payload["meta"]["returned"] = 1
    requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        if requests == 1:
            return httpx.Response(200, json=payload)
        return httpx.Response(
            status_code,
            json={"error": {"message": "Rate limit reached"}},
            headers={"X-RateLimit-Remaining": "0"},
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    with MarketauxProvider(
        "test-key",
        client=client,
        raw_directory=tmp_path / "raw",
        request_ledger_path=tmp_path / "usage.sqlite3",
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(symbols=["SAMP.XPAR"], published_after=date(2025, 1, 1), limit=1)
        )

    assert requests == 2
    assert len(result.items) == 1
    assert f"HTTP {status_code}" in (result.stopped_reason or "")
    assert result.quota_remaining == 0
    assert len(list((tmp_path / "raw").glob("*.json"))) == 2


def test_marketaux_local_budget_never_exceeds_one_hundred_requests(tmp_path):
    ledger_path = tmp_path / "usage.sqlite3"
    today = datetime.now(UTC).date().isoformat()
    with sqlite3.connect(ledger_path) as connection:
        connection.execute(
            "CREATE TABLE marketaux_daily_usage "
            "(utc_date TEXT PRIMARY KEY, request_count INTEGER NOT NULL)"
        )
        connection.execute(
            "INSERT INTO marketaux_daily_usage VALUES (?, ?)",
            (today, MAX_DAILY_REQUESTS),
        )

    requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(200, json=load_fixture("marketaux_news.json"))

    client = httpx.Client(transport=httpx.MockTransport(respond))
    with MarketauxProvider(
        "test-key",
        client=client,
        raw_directory=tmp_path / "raw",
        request_ledger_path=ledger_path,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(symbols=["SAMP.XPAR"], published_after=date(2025, 1, 1))
        )

    assert requests == 0
    assert result.items == []
    assert "100 Marketaux requests" in (result.stopped_reason or "")
    with sqlite3.connect(ledger_path) as connection:
        assert (
            connection.execute(
                "SELECT request_count FROM marketaux_daily_usage WHERE utc_date = ?",
                (today,),
            ).fetchone()[0]
            == MAX_DAILY_REQUESTS
        )


def test_news_url_normalization_removes_tracking_and_lowercases_host():
    normalized = normalize_news_url(
        "HTTPS://News.Example:443/article?utm_campaign=x&id=42&FBCLID=abc#section"
    )

    assert normalized == "https://news.example/article?id=42"


def test_news_upsert_deduplicates_by_normalized_url(tmp_path):
    payload = load_fixture("marketaux_news.json")["data"][0]
    first = NewsItem.model_validate(
        {**payload, "url": "https://example.com/news/results?utm_source=first"}
    )
    replacement = first.model_copy(
        update={
            "uuid": "article-002",
            "url": "https://EXAMPLE.com/news/results?fbclid=tracking",
            "title": "Updated title",
        }
    )
    path = tmp_path / "news.parquet"

    assert upsert_news([first], path) == 1
    assert upsert_news([replacement], path) == 1

    stored = read_news(path)
    assert len(stored) == 1
    assert stored.iloc[0]["uuid"] == "article-001"
    assert stored.iloc[0]["title"] == first.title
    assert stored.iloc[0]["normalized_url"] == "https://example.com/news/results"


def test_news_upsert_persists_estimated_publication_dates(tmp_path):
    payload = load_fixture("marketaux_news.json")["data"][0]
    estimated = NewsItem.model_validate(
        {
            **payload,
            "date_estimated": True,
            "published_at": "2025-01-03T09:00:00Z",
        }
    )
    path = tmp_path / "news.parquet"

    assert upsert_news([estimated], path) == 1
    assert bool(read_news(path).iloc[0]["date_estimated"])


def test_news_upsert_persists_enrichment_tags_as_list_columns(tmp_path):
    payload = load_fixture("marketaux_news.json")["data"][0]
    tagged = NewsItem.model_validate(
        {
            **payload,
            "tickers": ["AIR.PA"],
            "sectors": ["Industrials"],
            "themes": ["equities_general"],
        }
    )
    untagged = tagged.model_copy(
        update={
            "uuid": "article-untagged",
            "title": "Macro market update",
            "url": "https://example.com/macro",
            "tickers": [],
            "sectors": [],
            "themes": [],
        }
    )
    path = tmp_path / "news.parquet"

    assert upsert_news([tagged, untagged], path) == 2

    stored = read_news(path)
    tagged_row = stored.loc[stored["uuid"] == tagged.uuid].iloc[0]
    untagged_row = stored.loc[stored["uuid"] == untagged.uuid].iloc[0]
    assert list(tagged_row["tickers"]) == ["AIR.PA"]
    assert list(tagged_row["sectors"]) == ["Industrials"]
    assert list(tagged_row["themes"]) == ["equities_general"]
    assert list(untagged_row["tickers"]) == []
    assert list(untagged_row["sectors"]) == []
    assert list(untagged_row["themes"]) == []


def test_news_upsert_deduplicates_titles_and_reads_legacy_parquet(tmp_path):
    payload = load_fixture("marketaux_news.json")["data"][0]
    first = NewsItem.model_validate(
        {
            **payload,
            "title": "Company announces results!",
            "url": "https://example.com/first",
            "fetched_at": "2025-01-01T10:00:00Z",
        }
    )
    second = first.model_copy(
        update={
            "uuid": "article-002",
            "title": " company   announces results ",
            "url": "https://example.com/second",
            "fetched_at": datetime(2025, 1, 2, tzinfo=UTC),
        }
    )
    path = tmp_path / "news.parquet"

    assert upsert_news([first], path) == 1
    pd.read_parquet(path).drop(
        columns=["title_hash", "date_estimated", "tickers", "sectors", "themes"]
    ).to_parquet(
        path,
        index=False,
    )
    assert upsert_news([second], path) == 1

    stored = read_news(path)
    assert len(stored) == 1
    assert stored.iloc[0]["uuid"] == "article-001"
    assert stored.iloc[0]["title_hash"]
    assert not stored.iloc[0]["date_estimated"]


def test_news_upsert_keeps_earliest_cross_source_item_and_source_attribution(tmp_path):
    payload = load_fixture("marketaux_news.json")["data"][0]
    earliest = NewsItem.model_validate(
        {
            **payload,
            "title": "Airbus announces a major order",
            "url": "https://les-echos.example/airbus-order",
            "source": "les_echos_finance_marches",
            "published_at": "2025-01-15T08:00:00Z",
            "tickers": ["AIR.PA"],
            "sectors": ["Industrials"],
            "themes": ["equities_general"],
        }
    )
    duplicate = earliest.model_copy(
        update={
            "uuid": "article-002",
            "url": "https://easybourse.example/airbus-order",
            "source": "easybourse_articles",
            "publisher": "Reuters",
            "published_at": datetime(2025, 1, 15, 9, tzinfo=UTC),
            "tickers": ["AI.PA"],
            "sectors": ["Industrials", "Materials"],
            "themes": ["earnings"],
        }
    )
    path = tmp_path / "news.parquet"

    assert upsert_news([earliest], path) == 1
    assert upsert_news([duplicate], path) == 1

    stored = read_news(path)
    assert stored.iloc[0]["uuid"] == earliest.uuid
    assert stored.iloc[0]["source"] == "les_echos_finance_marches"
    assert json.loads(stored.iloc[0]["duplicate_sources"]) == ["easybourse_articles"]
    assert stored.iloc[0]["publisher"] == "Reuters"
    assert list(stored.iloc[0]["tickers"]) == ["AIR.PA", "AI.PA"]
    assert list(stored.iloc[0]["sectors"]) == ["Industrials", "Materials"]
    assert list(stored.iloc[0]["themes"]) == ["equities_general", "earnings"]


def test_news_upsert_deduplicates_titles_only_within_48_hours(tmp_path):
    payload = load_fixture("marketaux_news.json")["data"][0]
    title = "Économie : l'été d'Airbus"
    earliest = NewsItem.model_validate(
        {
            **payload,
            "title": title,
            "url": "https://les-echos.example/story",
            "source": "les_echos",
            "published_at": "2025-01-01T00:00:00Z",
        }
    )
    inside_window = earliest.model_copy(
        update={
            "uuid": "article-002",
            "title": "Economie l ete d Airbus",
            "url": "https://easybourse.example/story",
            "source": "easybourse",
            "published_at": datetime(2025, 1, 2, 23, 59, tzinfo=UTC),
        }
    )
    outside_window = inside_window.model_copy(
        update={
            "uuid": "article-003",
            "url": "https://abc-bourse.example/story",
            "source": "abc_bourse",
            "published_at": datetime(2025, 1, 3, 0, 1, tzinfo=UTC),
        }
    )
    path = tmp_path / "news.parquet"

    assert upsert_news([outside_window, inside_window, earliest], path) == 2

    stored = read_news(path).sort_values("published_at")
    assert list(stored["uuid"]) == [earliest.uuid, outside_window.uuid]
    assert json.loads(stored.iloc[0]["duplicate_sources"]) == ["easybourse"]
    assert json.loads(stored.iloc[1]["duplicate_sources"]) == []


def test_news_title_hash_strips_accents_punctuation_and_case():
    assert normalize_news_title_hash("Économie, l'été!") == normalize_news_title_hash(
        "ECONOMIE l ete"
    )


def test_news_coverage_counts_recent_articles_by_ticker_and_feed():
    news = pd.DataFrame(
        {
            "published_at": [
                "2025-01-19T10:00:00Z",
                "2025-01-10T10:00:00Z",
                "2025-01-18T10:00:00Z",
            ],
            "source": ["amf_news", "easybourse_articles", "les_echos_finance_marches"],
            "duplicate_sources": ['["easybourse_articles"]', "[]", "[]"],
            "entities": [
                '[{"symbol":"AIR.PA","name":"Airbus"}]',
                '[{"symbol":"AIR.PA","name":"Airbus"}]',
                "[]",
            ],
        }
    )

    report = news_coverage_report(
        news,
        ["AIR.PA", "AI.PA"],
        now=datetime(2025, 1, 20, tzinfo=UTC),
        feed_names=[
            "amf_news",
            "easybourse_articles",
            "les_echos_finance_marches",
            "abcbourse_news",
        ],
    )

    assert report.per_ticker == {"AIR.PA": 1, "AI.PA": 0}
    assert report.per_feed == {
        "amf_news": 1,
        "easybourse_articles": 1,
        "les_echos_finance_marches": 1,
        "abcbourse_news": 0,
    }
    assert report.no_ticker_count == 1
    assert report.no_ticker_share == 0.5
    assert report.duplicate_items == 1
    assert report.zero_feeds == ["abcbourse_news"]


def test_news_coverage_uses_enrichment_ticker_lists():
    news = pd.DataFrame(
        {
            "published_at": ["2025-01-19T10:00:00Z", "2025-01-19T11:00:00Z"],
            "source": ["feed", "feed"],
            "tickers": [["AIR.PA"], []],
        }
    )

    report = news_coverage_report(
        news,
        ["AIR.PA"],
        now=datetime(2025, 1, 20, tzinfo=UTC),
    )

    assert report.per_ticker == {"AIR.PA": 1}
    assert report.no_ticker_count == 1
    assert report.no_ticker_share == 0.5


def test_news_validation_detects_duplicates_future_publication_and_empty_titles():
    news = pd.DataFrame(
        {
            "title": [" ", "Second title", "Second title!"],
            "url": [
                "https://example.com/article?utm_source=one",
                "https://EXAMPLE.com/article?fbclid=two",
                "https://example.com/other",
            ],
            "published_at": [
                "2025-01-01T00:00:00Z",
                "2025-01-03T00:00:00Z",
                "2025-01-02T00:00:00Z",
            ],
        }
    )

    report = validate_news(news, now=datetime(2025, 1, 2, tzinfo=UTC))

    assert not report.is_valid
    assert {issue.code for issue in report.issues} == {
        "empty_news_title",
        "future_news_published_at",
        "duplicate_news_url",
        "duplicate_news_title",
    }
