import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from finagent.news.base import NewsQuery
from finagent.news.rss import RssProvider, _RssStateStore
from finagent.universe import Stock

FIXTURES_PATH = Path(__file__).parent / "fixtures"
RSS_FIXTURE = FIXTURES_PATH / "rss_news.xml"
AGGREGATOR_FIXTURE = FIXTURES_PATH / "rss_aggregator.xml"
AMF_FIXTURE = FIXTURES_PATH / "rss_amf.xml"
GOOGLE_FIXTURE = FIXTURES_PATH / "rss_google_news.xml"
EMPTY_FIXTURE = FIXTURES_PATH / "rss_empty.xml"
MALFORMED_FIXTURE = FIXTURES_PATH / "rss_malformed.xml"
MISSING_DATES_FIXTURE = FIXTURES_PATH / "rss_missing_dates.xml"
DROP_REASONS_FIXTURE = FIXTURES_PATH / "rss_drop_reasons.xml"


def _feed_response(
    content: bytes,
    content_type: str = "application/rss+xml",
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    response_headers = {"Content-Type": content_type}
    if headers:
        response_headers.update(headers)
    return httpx.Response(
        200,
        content=content,
        headers=response_headers,
    )


def _stocks() -> list[Stock]:
    return [
        Stock(
            ticker="AIR.PA",
            name="Airbus",
            isin="NL0000235190",
            sector="Industrials",
        ),
        Stock(
            ticker="AI.PA",
            name="Air Liquide",
            isin="FR0000120073",
            sector="Industrials",
        ),
        Stock(
            ticker="TTE.PA",
            name="TotalEnergies",
            isin="FR0000120271",
            sector="Energy",
            aliases=["Total", "TotalEnergies"],
            exclude_patterns=[r"\btotal\s+(?:de|des|du|la|les)\b"],
        ),
    ]


def _write_config(
    path: Path,
    url: str,
    *,
    name: str = "Test Finance",
    kind: str = "general",
) -> None:
    path.write_text(
        "feeds:\n"
        f"  - name: {name}\n"
        f'    url: "{url}"\n'
        "    language: fr\n"
        f"    kind: {kind}\n"
        "    enabled: true\n"
        "    poll_interval_minutes: 60\n"
        "    terms_checked: true\n",
        encoding="utf-8",
    )


def test_rss_provider_parses_fixture_tags_items_and_checks_robots(tmp_path):
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _feed_response(RSS_FIXTURE.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 2),
                symbols=["AIR.PA"],
                language="fr",
            )
        )

    assert len(result.items) == 3
    article = result.items[0]
    assert article.title == "Airbus results announced"
    assert article.description == "Air Liquide also reported results."
    assert article.url == "https://news.example/airbus?utm_source=feed"
    assert article.source == "Test Finance"
    assert article.language == "fr"
    assert article.published_at.isoformat() == "2025-01-03T09:00:00+00:00"
    assert {entity.symbol for entity in article.entities} == {"AIR.PA", "AI.PA"}
    assert set(article.tickers) == {"AIR.PA", "AI.PA"}
    assert article.sectors == ["Industrials"]
    assert requests[0].url.path == "/robots.txt"
    assert requests[1].url.path == "/feed.xml"
    assert all(request.headers["user-agent"].startswith("fin-agent/") for request in requests)


def test_rss_until_filters_before_limiting_historical_results(tmp_path):
    headers = []

    def respond(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        headers.append(request.headers)
        return _feed_response(RSS_FIXTURE.read_bytes(), headers={"ETag": '"current"'})

    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=httpx.Client(transport=httpx.MockTransport(respond)),
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(published_after=date(2025, 1, 1), limit=1), until=date(2025, 1, 2)
        )
        full = provider.fetch_news(
            NewsQuery(published_after=date(2025, 1, 2), limit=1), force=True, all_items=True
        )
    assert [item.title for item in result.items] == ["Le total des ventes progresse"]
    assert len(full.items) == 3
    assert "if-none-match" not in headers[1]


def test_rss_provider_respects_robots_disallow(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /feed.xml\n")
        raise AssertionError("Disallowed feed should not be requested")

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(NewsQuery(published_after=date(2025, 1, 1)))

    assert result.items == []
    assert "robots.txt disallows" in result.skipped_feeds[0]


def test_rss_provider_requires_terms_review_before_ingestion(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"Unreviewed feed made a request: {request.url}")

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    config_path.write_text(
        "feeds:\n"
        "  - name: Test Finance\n"
        "    url: https://news.example/feed.xml\n"
        "    language: fr\n"
        "    kind: general\n"
        "    enabled: true\n"
        "    poll_interval_minutes: 60\n"
        "    terms_checked: false\n",
        encoding="utf-8",
    )
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(NewsQuery(published_after=date(2025, 1, 1)))

    assert result.items == []
    assert result.skipped_feeds == ["Test Finance: terms_checked is false"]


def test_rss_provider_parses_atom_iso_timestamps(tmp_path):
    atom_payload = b"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <title>Airbus outlook</title>
        <link href="https://news.example/atom-airbus" />
        <updated>2025-01-03T09:00:00Z</updated>
        <summary>Airbus updates its outlook.</summary>
      </entry>
    </feed>
    """

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _feed_response(atom_payload, "application/atom+xml")

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 3),
                symbols=["AIR.PA"],
                language="fr",
            )
        )

    assert len(result.items) == 1
    assert result.items[0].published_at.isoformat() == "2025-01-03T09:00:00+00:00"


def test_rss_provider_uses_conditional_get_and_honors_poll_interval(tmp_path):
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if len([item for item in requests if item.url.path == "/feed.xml"]) == 1:
            return _feed_response(
                RSS_FIXTURE.read_bytes(),
                headers={
                    "ETag": '"feed-v1"',
                    "Last-Modified": "Fri, 03 Jan 2025 09:00:00 GMT",
                },
            )
        assert request.headers["if-none-match"] == '"feed-v1"'
        assert request.headers["if-modified-since"] == "Fri, 03 Jan 2025 09:00:00 GMT"
        return httpx.Response(304)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        query = NewsQuery(
            published_after=date(2025, 1, 3),
            symbols=["AIR.PA"],
            language="fr",
        )
        initial = provider.fetch_news(query)
        interval_skip = provider.fetch_news(query)
        conditional = provider.fetch_news(query, force=True)

    assert len(initial.items) == 3
    assert interval_skip.items == []
    assert "poll interval has not elapsed" in interval_skip.skipped_feeds[0]
    assert conditional.items == []
    assert len([item for item in requests if item.url.path == "/feed.xml"]) == 2
    assert provider.last_run_stats[0].outcome == "not_modified"


def test_rss_provider_retries_temporary_server_errors(tmp_path):
    feed_requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal feed_requests
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        feed_requests += 1
        if feed_requests == 1:
            return httpx.Response(503)
        return _feed_response(RSS_FIXTURE.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        max_attempts=2,
        retry_delay_seconds=0,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 3),
                symbols=["AIR.PA"],
                language="fr",
            )
        )

    assert feed_requests == 2
    assert len(result.items) == 3


def test_feeds_check_reports_fields_and_sample_titles(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/feed.xml":
            return httpx.Response(302, headers={"Location": "/redirected.xml"})
        return _feed_response(RSS_FIXTURE.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        reports = provider.check_feeds()
        fresh_threshold = provider.check_feeds(stale_after_days=3650)[0]

    assert len(reports) == 1
    assert reports[0].robots_status == 404
    assert reports[0].robots_allowed
    assert reports[0].http_status == 200
    assert reports[0].entry_count == 3
    assert reports[0].fields_present["title"] == 3
    assert reports[0].fields_present["link"] == 3
    assert reports[0].sample_titles[0] == "Airbus results announced"
    assert reports[0].status == "OK"
    assert reports[0].final_url == "https://news.example/redirected.xml"
    assert reports[0].content_type == "application/rss+xml"
    assert reports[0].newest_published_at == datetime(2025, 1, 3, 9, tzinfo=UTC)
    assert reports[0].oldest_published_at == datetime(2025, 1, 1, 9, tzinfo=UTC)
    assert reports[0].response_time_ms is not None
    assert reports[0].stale
    assert not fresh_threshold.stale


def test_feeds_check_reports_http_errors(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/feed.xml":
            return httpx.Response(302, headers={"Location": "/forbidden.xml"})
        return httpx.Response(403)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        report = provider.check_feeds()[0]

    assert report.http_status == 403
    assert report.entry_count == 0
    assert "HTTP 403" in (report.error or "")
    assert report.status == "HTTP_ERROR"
    assert report.final_url == "https://news.example/forbidden.xml"


def test_feeds_check_classifies_feed_timeouts(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ReadTimeout("read timed out", request=request)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        max_attempts=1,
        retry_delay_seconds=0,
        per_host_interval_seconds=0,
    ) as provider:
        report = provider.check_feeds()[0]

    assert report.status == "TIMEOUT"
    assert "request failed" in (report.error or "")


def test_feeds_check_distinguishes_empty_parse_error_and_disabled(tmp_path):
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/empty.xml":
            return _feed_response(EMPTY_FIXTURE.read_bytes())
        if request.url.path == "/malformed.xml":
            return _feed_response(MALFORMED_FIXTURE.read_bytes())
        raise AssertionError(f"Disabled feed was fetched: {request.url}")

    config_path = tmp_path / "feeds.yaml"
    config_path.write_text(
        "feeds:\n"
        "  - name: empty\n"
        "    url: https://news.example/empty.xml\n"
        "    language: fr\n"
        "    enabled: true\n"
        "    terms_checked: true\n"
        "  - name: malformed\n"
        "    url: https://news.example/malformed.xml\n"
        "    language: fr\n"
        "    enabled: true\n"
        "    terms_checked: true\n"
        "  - name: disabled\n"
        "    url: https://news.example/disabled.xml\n"
        "    language: fr\n"
        "    enabled: false\n"
        "    terms_checked: false\n",
        encoding="utf-8",
    )
    client = httpx.Client(transport=httpx.MockTransport(respond))
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        reports = provider.check_feeds()

    assert [report.status for report in reports] == ["EMPTY", "PARSE_ERROR", "DISABLED"]
    assert reports[1].bozo
    assert reports[1].bozo_exception
    assert not any(request.url.path == "/disabled.xml" for request in requests)


def test_rss_state_migrates_legacy_validators_without_modifying_source(tmp_path):
    legacy_path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(legacy_path) as connection:
        connection.execute(
            """
            CREATE TABLE rss_feed_state (
                feed_key TEXT PRIMARY KEY,
                last_checked_at TEXT NOT NULL,
                etag TEXT,
                last_modified TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO rss_feed_state
            VALUES ('legacy-feed', '2025-01-03T09:00:00+00:00', '"tag"', 'Fri, 03 Jan 2025 09:00:00 GMT')
            """
        )
        connection.execute(
            "CREATE TABLE rss_host_requests (host TEXT PRIMARY KEY, requested_at REAL NOT NULL)"
        )
        connection.execute("INSERT INTO rss_host_requests VALUES ('news.example', 123.0)")

    state_path = tmp_path / "new" / "state.sqlite3"
    state = _RssStateStore(state_path, legacy_path=legacy_path).get_feed("legacy-feed")

    assert state is not None
    assert state.etag == '"tag"'
    assert state.last_modified == "Fri, 03 Jan 2025 09:00:00 GMT"
    assert state.last_success_at == datetime(2025, 1, 3, 9, tzinfo=UTC)
    assert state.last_entry_count is None
    with sqlite3.connect(legacy_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM rss_feed_state").fetchone()[0] == 1


def test_first_fetch_ignores_since_and_persists_feed_state(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _feed_response(
            RSS_FIXTURE.read_bytes(),
            headers={
                "ETag": '"first-fetch"',
                "Last-Modified": "Fri, 03 Jan 2025 09:00:00 GMT",
            },
        )

    state_path = tmp_path / "state.sqlite3"
    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=state_path,
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2026, 12, 11),
                symbols=["AIR.PA"],
                language="fr",
            )
        )
        stats = provider.last_run_stats[0]

    assert [item.title for item in result.items] == [
        "Airbus results announced",
        "Le total des ventes progresse",
        "TotalEnergies annonce un investissement",
    ]
    assert stats.first_fetch
    assert stats.fetched_entries == stats.parsed_entries == 3
    assert stats.stored == 3
    with sqlite3.connect(state_path) as connection:
        state = connection.execute(
            """
            SELECT etag, last_modified, last_success_at, last_entry_count
            FROM rss_feed_state WHERE feed_key = 'Test Finance'
            """
        ).fetchone()
    assert state == (
        '"first-fetch"',
        "Fri, 03 Jan 2025 09:00:00 GMT",
        state[2],
        3,
    )
    assert datetime.fromisoformat(state[2]).tzinfo is not None


def test_empty_first_response_is_reported_as_an_error(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _feed_response(EMPTY_FIXTURE.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(NewsQuery(published_after=date(2025, 1, 1)))

    assert result.items == []
    assert "First successful fetch returned 0 parsed entries" in result.skipped_feeds[0]
    assert provider.last_run_stats[0].outcome == "empty_feed"


def test_malformed_xml_is_reported_even_when_entries_are_recovered(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _feed_response(MALFORMED_FIXTURE.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(published_after=date(2025, 1, 1), symbols=["AIR.PA"])
        )

    assert provider.last_run_stats[0].outcome == "parse_error"
    assert "Feed parser reported" in (provider.last_run_stats[0].error or "")
    assert result.skipped_feeds


def test_missing_dates_fall_back_to_updated_then_fetched_at(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return _feed_response(MISSING_DATES_FIXTURE.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2026, 12, 11),
                symbols=["AIR.PA"],
                language="fr",
            )
        )

    by_title = {item.title: item for item in result.items}
    updated_item = by_title["Airbus updated outlook"]
    estimated_item = by_title["Airbus undated update"]
    assert updated_item.published_at == datetime(2025, 1, 3, 9, tzinfo=UTC)
    assert not updated_item.date_estimated
    assert estimated_item.date_estimated
    assert estimated_item.published_at == estimated_item.fetched_at
    assert provider.last_run_stats[0].estimated_dates == 1


def test_ingestion_counts_each_drop_reason(tmp_path):
    feed_requests = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal feed_requests
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        feed_requests += 1
        content = RSS_FIXTURE if feed_requests == 1 else DROP_REASONS_FIXTURE
        return _feed_response(content.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        query = NewsQuery(
            published_after=date(2025, 1, 3),
            symbols=["AIR.PA"],
            language="fr",
        )
        provider.fetch_news(query)
        result = provider.fetch_news(query, force=True)
        stats = provider.last_run_stats[0]

    untagged = next(item for item in result.items if item.title == "Market closes higher")
    assert untagged.tickers == []
    assert untagged.entities == []
    assert stats.dropped_by_reason == {
        "date_filter": 1,
        "date_parse_failure": 0,
        "dedup_url": 1,
        "dedup_title_hash": 1,
        "invalid_metadata": 1,
    }
    assert stats.stored == 3
    assert stats.outcome == "ok"


def test_rss_provider_keeps_aggregator_attribution_and_regulatory_type(tmp_path):
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path.endswith("aggregator.xml"):
            return _feed_response(AGGREGATOR_FIXTURE.read_bytes())
        return _feed_response(AMF_FIXTURE.read_bytes())

    config_path = tmp_path / "feeds.yaml"
    config_path.write_text(
        "feeds:\n"
        "  - name: easybourse_articles\n"
        "    url: https://news.example/aggregator.xml\n"
        "    language: fr\n"
        "    kind: general\n"
        "    enabled: true\n"
        "    poll_interval_minutes: 60\n"
        "    terms_checked: true\n"
        "  - name: amf_news\n"
        "    url: https://news.example/amf.xml\n"
        "    language: fr\n"
        "    kind: regulatory\n"
        "    enabled: true\n"
        "    poll_interval_minutes: 60\n"
        "    terms_checked: true\n",
        encoding="utf-8",
    )
    client = httpx.Client(transport=httpx.MockTransport(respond))
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 3),
                language="fr",
            )
        )

    assert len(result.items) == 2
    aggregator = next(item for item in result.items if item.source == "easybourse_articles")
    regulatory = next(item for item in result.items if item.source == "amf_news")
    assert aggregator.publisher == "Reuters"
    assert aggregator.item_type == "press"
    assert regulatory.item_type == "regulatory"
    assert requests


def test_google_news_source_and_company_pretag_are_preserved(tmp_path):
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        assert "q=%22Airbus%22+when%3A1d" in str(request.url)
        return _feed_response(GOOGLE_FIXTURE.read_bytes())

    config_path = tmp_path / "feeds.yaml"
    _write_config(
        config_path,
        "https://news.google.com/rss/search?q={query}&hl=fr&gl=FR&ceid=FR:fr",
        name="google_news_company",
        kind="per_company",
    )
    client = httpx.Client(transport=httpx.MockTransport(respond))
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 3),
                symbols=["AIR.PA"],
                language="fr",
            )
        )

    assert len(result.items) == 1
    item = result.items[0]
    assert item.url == "https://news.google.com/rss/articles/example-id?oc=5"
    assert item.publisher == "Reuters"
    assert {entity.symbol for entity in item.entities} == {"AIR.PA"}


def test_google_news_company_requests_are_capped_per_run(tmp_path):
    feed_requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        feed_requests.append(request)
        return _feed_response(GOOGLE_FIXTURE.read_bytes())

    config_path = tmp_path / "feeds.yaml"
    _write_config(
        config_path,
        "https://news.google.com/rss/search?q={query}&hl=fr&gl=FR&ceid=FR:fr",
        name="google_news_company",
        kind="per_company",
    )
    client = httpx.Client(transport=httpx.MockTransport(respond))
    with RssProvider(
        feeds_path=config_path,
        state_path=tmp_path / "state.sqlite3",
        stocks=_stocks(),
        client=client,
        max_google_companies=2,
        per_host_interval_seconds=0,
    ) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 3),
                symbols=[stock.ticker for stock in _stocks()],
                language="fr",
            )
        )

    assert len(feed_requests) == 2
    assert len(result.items) == 2
