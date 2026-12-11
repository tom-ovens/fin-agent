"""RSS news provider that stores feed metadata only."""

from __future__ import annotations

import email.utils
import html
import logging
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Self
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from uuid import NAMESPACE_URL, uuid5

import httpx
import yaml
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, ValidationError

from finagent.news.base import NewsEntity, NewsFetchResult, NewsItem, NewsProvider, NewsQuery
from finagent.news.storage import normalize_news_url
from finagent.news.tagging import EntityTagger
from finagent.universe import Stock, load_universe

logger = logging.getLogger(__name__)
DEFAULT_FEEDS_PATH = Path("config/feeds.yaml")
USER_AGENT = "fin-agent/0.1 (CAC 40 news metadata reader)"


class RssFeed(BaseModel):
    """A configured RSS or Atom feed."""

    model_config = ConfigDict(frozen=True)

    name: str
    url: AnyHttpUrl
    language: str


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


class RssProvider(NewsProvider):
    """Read configured RSS/Atom feeds and return metadata without fetching articles."""

    def __init__(
        self,
        *,
        feeds_path: Path = DEFAULT_FEEDS_PATH,
        stocks: Sequence[Stock] | None = None,
        client: httpx.Client | None = None,
        max_attempts: int = 3,
        retry_delay_seconds: float = 0.5,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if retry_delay_seconds < 0:
            raise ValueError("retry_delay_seconds cannot be negative")

        self.feeds = _load_feeds(feeds_path)
        self.stocks = list(stocks) if stocks is not None else load_universe()
        self._stocks_by_ticker = {stock.ticker: stock for stock in self.stocks}
        self._tagger = EntityTagger(self.stocks)
        self._client = client or httpx.Client(timeout=httpx.Timeout(20.0))
        self._owns_client = client is None
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds
        self._robots_checked: set[str] = set()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the HTTP client if this provider created it."""
        if self._owns_client:
            self._client.close()

    def fetch_news(self, query: NewsQuery) -> NewsFetchResult:
        """Fetch feeds, tag mentions, and return metadata within the query window."""
        items: list[NewsItem] = []
        requested_symbols = set(query.symbols)

        for feed in self.feeds:
            feed_url = str(feed.url)
            response = self._get_feed(feed_url)
            fetched_at = datetime.now(UTC)
            parsed_items = _parse_feed(response.content)
            for entry in parsed_items:
                title = entry["title"].strip()
                summary = _summary_text(entry["summary"])
                link = urljoin(feed_url, entry["url"].strip())
                published_at = _parse_published_at(entry["published_at"])
                if published_at.date() < query.published_after:
                    continue
                tickers = self._tagger.tag(title, summary)
                if requested_symbols and not requested_symbols.intersection(tickers):
                    continue

                entities = [
                    NewsEntity(symbol=ticker, name=self._stocks_by_ticker[ticker].name)
                    for ticker in tickers
                ]
                items.append(
                    NewsItem(
                        uuid=str(uuid5(NAMESPACE_URL, normalize_news_url(link))),
                        title=title,
                        description=summary or None,
                        url=link,
                        source=feed.name,
                        language=feed.language,
                        published_at=published_at,
                        fetched_at=fetched_at,
                        entities=entities,
                    )
                )

        items.sort(key=lambda item: (item.published_at, item.uuid), reverse=True)
        return NewsFetchResult(items=items[: query.limit])

    def _check_robots(self, feed_url: str) -> None:
        parsed_url = urlsplit(feed_url)
        origin = urlunsplit((parsed_url.scheme, parsed_url.netloc, "", "", ""))
        if origin in self._robots_checked:
            return

        robots_url = urlunsplit((parsed_url.scheme, parsed_url.netloc, "/robots.txt", "", ""))
        response = self._client.get(
            robots_url,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        )
        if response.status_code == 404:
            self._robots_checked.add(origin)
            return
        if not response.is_success:
            raise RuntimeError(
                f"Could not verify robots.txt for {origin}: HTTP {response.status_code}"
            )

        parser = RobotFileParser(robots_url)
        parser.parse(response.text.splitlines())
        if not parser.can_fetch(USER_AGENT, feed_url):
            raise PermissionError(f"robots.txt disallows fetching RSS feed: {feed_url}")
        self._robots_checked.add(origin)

    def _get_feed(self, feed_url: str) -> httpx.Response:
        for attempt in range(1, self.max_attempts + 1):
            current_url = feed_url
            response: httpx.Response | None = None
            request_error: httpx.RequestError | None = None
            for redirect_count in range(6):
                self._check_robots(current_url)
                try:
                    response = self._client.get(
                        current_url,
                        headers={"User-Agent": USER_AGENT},
                        follow_redirects=False,
                    )
                except httpx.RequestError as exc:
                    request_error = exc
                    break

                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise RuntimeError("RSS feed redirect omitted the Location header")
                    if redirect_count == 5:
                        raise RuntimeError("RSS feed exceeded the redirect limit")
                    current_url = urljoin(current_url, location)
                    continue
                break

            if request_error is not None:
                if attempt == self.max_attempts:
                    raise RuntimeError("RSS feed request failed after retries") from request_error
                logger.warning(
                    "RSS request failed (%s), attempt %d/%d",
                    type(request_error).__name__,
                    attempt,
                    self.max_attempts,
                )
                time.sleep(self.retry_delay_seconds * (2 ** (attempt - 1)))
                continue
            if response is None:
                raise RuntimeError("RSS feed request did not return a response")

            if response.status_code == 429 or response.status_code >= 500:
                if attempt == self.max_attempts:
                    raise RuntimeError(
                        f"RSS feed returned HTTP {response.status_code} after retries"
                    )
                logger.warning(
                    "RSS feed returned HTTP %d, attempt %d/%d",
                    response.status_code,
                    attempt,
                    self.max_attempts,
                )
                time.sleep(self.retry_delay_seconds * (2 ** (attempt - 1)))
                continue
            if response.is_error:
                raise RuntimeError(f"RSS feed returned HTTP {response.status_code}")
            return response

        raise RuntimeError("RSS feed request failed after retries")


def _load_feeds(path: Path) -> list[RssFeed]:
    if not path.is_file():
        raise FileNotFoundError(f"RSS feed configuration not found: {path}")
    raw_config = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw_config, dict) or not isinstance(raw_config.get("feeds"), list):
        raise TypeError("RSS feed configuration must contain a feeds[] list")
    try:
        feeds = [RssFeed.model_validate(feed) for feed in raw_config["feeds"]]
    except ValidationError as exc:
        raise ValueError(f"Invalid RSS feed configuration: {exc}") from exc
    if not feeds:
        raise ValueError("RSS feed configuration must contain at least one feed")
    return feeds


def _parse_feed(payload: bytes) -> list[dict[str, str]]:
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise ValueError("RSS response is not valid XML") from exc

    if _local_name(root.tag) == "feed":
        entries = [child for child in root if _local_name(child.tag) == "entry"]
    else:
        channel = next(
            (child for child in root if _local_name(child.tag) == "channel"),
            root,
        )
        entries = [child for child in channel if _local_name(child.tag) == "item"]

    parsed: list[dict[str, str]] = []
    for entry in entries:
        title = _child_text(entry, {"title"})
        link = _child_link(entry)
        published_at = _child_text(entry, {"pubdate", "published", "updated", "date"})
        summary = _child_text(entry, {"description", "summary"})
        if not title or not link or not published_at:
            logger.warning("Skipping RSS entry missing title, link, or publication date")
            continue
        parsed.append(
            {
                "title": title,
                "url": link,
                "published_at": published_at,
                "summary": summary,
            }
        )
    return parsed


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1].casefold()


def _child_text(element: ET.Element, names: set[str]) -> str:
    for child in element:
        if _local_name(child.tag) in names:
            return "".join(child.itertext()).strip()
    return ""


def _child_link(element: ET.Element) -> str:
    for child in element:
        if _local_name(child.tag) == "link":
            href = child.attrib.get("href")
            return (href or "".join(child.itertext())).strip()
    return ""


def _parse_published_at(value: str) -> datetime:
    try:
        published_at = email.utils.parsedate_to_datetime(value)
    except (TypeError, ValueError):
        published_at = None
    if published_at is None:
        try:
            published_at = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"Invalid RSS publication date: {value!r}") from exc
    if published_at.tzinfo is None or published_at.utcoffset() is None:
        raise ValueError(f"RSS publication date must include a timezone: {value!r}")
    return published_at.astimezone(UTC)


def _summary_text(value: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html.unescape(value))
    return re.sub(r"\s+", " ", " ".join(extractor.parts)).strip()
