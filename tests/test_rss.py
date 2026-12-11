from datetime import date
from pathlib import Path

import httpx

from finagent.news.base import NewsQuery
from finagent.news.rss import RssProvider
from finagent.universe import Stock

FIXTURES_PATH = Path(__file__).parent / "fixtures"
RSS_FIXTURE = FIXTURES_PATH / "rss_news.xml"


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


def _write_config(path: Path, url: str) -> None:
    path.write_text(
        f"feeds:\n  - name: Test Finance\n    url: {url}\n    language: fr\n",
        encoding="utf-8",
    )


def test_rss_provider_parses_fixture_tags_items_and_checks_robots(tmp_path):
    requests = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, content=RSS_FIXTURE.read_bytes())

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(feeds_path=config_path, stocks=_stocks(), client=client) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 2),
                symbols=["AIR.PA"],
                language="fr",
            )
        )

    assert len(result.items) == 1
    article = result.items[0]
    assert article.title == "Airbus results announced"
    assert article.description == "Air Liquide also reported results."
    assert article.url == "https://news.example/airbus?utm_source=feed"
    assert article.source == "Test Finance"
    assert article.language == "fr"
    assert article.published_at.isoformat() == "2025-01-03T09:00:00+00:00"
    assert {entity.symbol for entity in article.entities} == {"AIR.PA", "AI.PA"}
    assert requests[0].url.path == "/robots.txt"
    assert requests[1].url.path == "/feed.xml"
    assert all(request.headers["user-agent"].startswith("fin-agent/") for request in requests)


def test_rss_provider_respects_robots_disallow(tmp_path):
    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /feed.xml\n")
        raise AssertionError("Disallowed feed should not be requested")

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(feeds_path=config_path, stocks=_stocks(), client=client) as provider:
        try:
            provider.fetch_news(NewsQuery(published_after=date(2025, 1, 1)))
        except PermissionError as exc:
            assert "robots.txt disallows" in str(exc)
        else:
            raise AssertionError("Expected robots.txt restriction")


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
        return httpx.Response(200, content=atom_payload)

    client = httpx.Client(transport=httpx.MockTransport(respond))
    config_path = tmp_path / "feeds.yaml"
    _write_config(config_path, "https://news.example/feed.xml")
    with RssProvider(feeds_path=config_path, stocks=_stocks(), client=client) as provider:
        result = provider.fetch_news(
            NewsQuery(
                published_after=date(2025, 1, 3),
                symbols=["AIR.PA"],
                language="fr",
            )
        )

    assert len(result.items) == 1
    assert result.items[0].published_at.isoformat() == "2025-01-03T09:00:00+00:00"
