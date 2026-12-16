"""Polite multi-source RSS ingestion; linked articles are never fetched."""

from __future__ import annotations

import email.utils
import html
import logging
import re
import sqlite3
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from time import struct_time
from typing import Literal, Self
from urllib.parse import quote_plus, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo

import feedparser
import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from finagent.news.base import NewsEntity, NewsFetchResult, NewsItem, NewsProvider, NewsQuery
from finagent.news.storage import normalize_news_title_hash, normalize_news_url
from finagent.news.tagging import EntityTagger
from finagent.universe import Stock, load_universe

logger = logging.getLogger(__name__)
DEFAULT_FEEDS_PATH = Path("config/feeds.yaml")
DEFAULT_STATE_PATH = Path("data/state/rss-state.sqlite3")
LEGACY_STATE_PATH = Path("data/raw/news/rss-state.sqlite3")
USER_AGENT = "fin-agent/0.1 (CAC 40 news metadata reader)"
REDIRECT_STATUS_CODES = {301, 302, 303, 307, 308}
RETRY_STATUS_CODES = {408, 425, 429}
UPSTREAM_PUBLISHERS = ("Reuters", "Cercle Finance", "Zonebourse", "CompanyNews")


class RssFeed(BaseModel):
    """A configured RSS or Atom feed."""

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    url: str = Field(min_length=1)
    language: str = Field(min_length=2)
    kind: Literal["general", "regulatory", "per_company"] = "general"
    enabled: bool = True
    poll_interval_minutes: int = Field(default=60, ge=1)
    terms_checked: bool = False

    @model_validator(mode="after")
    def validate_feed_url(self) -> RssFeed:
        if self.kind not in {"general", "regulatory", "per_company"}:
            raise ValueError("kind must be general, regulatory, or per_company")
        if self.kind == "per_company" and "{query}" not in self.url:
            raise ValueError("per_company feed URLs must contain a {query} placeholder")
        if self.kind != "per_company" and "{query}" in self.url:
            raise ValueError("only per_company feed URLs may contain a {query} placeholder")
        parsed = urlsplit(self.url.replace("{query}", "query"))
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("feed URL must be an absolute HTTP(S) URL")
        return self


class FeedCheckReport(BaseModel):
    """Health check results for one configured feed."""

    feed_name: str
    url: str
    enabled: bool = True
    status: Literal["OK", "EMPTY", "HTTP_ERROR", "PARSE_ERROR", "TIMEOUT", "DISABLED"] = "OK"
    final_url: str | None = None
    content_type: str | None = None
    robots_status: int | None = None
    robots_allowed: bool = False
    robots_restriction: str | None = None
    http_status: int | None = None
    response_time_ms: float | None = None
    entry_count: int = 0
    fields_present: dict[str, int] = Field(default_factory=dict)
    newest_published_at: datetime | None = None
    oldest_published_at: datetime | None = None
    newest_age_seconds: float | None = None
    stale: bool = False
    bozo: bool = False
    bozo_exception: str | None = None
    sample_titles: list[str] = Field(default_factory=list)
    error: str | None = None


class FeedIngestionStats(BaseModel):
    """Counts and outcome for one RSS feed during an ingestion run."""

    feed_name: str
    fetched_entries: int = 0
    fetched_bytes: int = 0
    parsed_entries: int = 0
    estimated_dates: int = 0
    dropped_by_reason: dict[str, int] = Field(
        default_factory=lambda: {
            "date_filter": 0,
            "date_parse_failure": 0,
            "dedup_url": 0,
            "dedup_title_hash": 0,
            "invalid_metadata": 0,
        }
    )
    stored: int = 0
    outcome: Literal[
        "not_requested",
        "ok",
        "empty_feed",
        "parse_error",
        "http_error",
        "timeout",
        "not_modified",
        "poll_skipped",
        "no_new_entries",
        "disabled",
        "terms_unchecked",
    ] = "not_requested"
    http_status: int | None = None
    first_fetch: bool = False
    error: str | None = None


class RssFeedError(RuntimeError):
    """A feed could not be safely requested or parsed."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        timed_out: bool = False,
        final_url: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.timed_out = timed_out
        self.final_url = final_url


class RssRobotsDisallowed(RssFeedError):
    """The feed path is disallowed by its host's robots.txt."""


@dataclass(frozen=True)
class _FeedState:
    last_checked_at: datetime
    etag: str | None
    last_modified: str | None
    last_success_at: datetime | None
    last_entry_count: int | None


@dataclass(frozen=True)
class _RobotsPolicy:
    status_code: int
    allowed: bool
    restriction: str | None = None
    timed_out: bool = False


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


class _RssStateStore:
    def __init__(self, path: Path, legacy_path: Path | None = None) -> None:
        self.path = path
        was_existing = path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS rss_feed_state (
                    feed_key TEXT PRIMARY KEY,
                    last_checked_at TEXT NOT NULL,
                    etag TEXT,
                    last_modified TEXT,
                    last_success_at TEXT,
                    last_entry_count INTEGER
                )
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(rss_feed_state)")}
            if "last_success_at" not in columns:
                connection.execute("ALTER TABLE rss_feed_state ADD COLUMN last_success_at TEXT")
            if "last_entry_count" not in columns:
                connection.execute("ALTER TABLE rss_feed_state ADD COLUMN last_entry_count INTEGER")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS rss_host_requests (
                    host TEXT PRIMARY KEY,
                    requested_at REAL NOT NULL
                )
                """
            )
        if not was_existing and legacy_path is not None and legacy_path.is_file():
            self._import_legacy_state(legacy_path)

    def _import_legacy_state(self, legacy_path: Path) -> None:
        uri = f"file:{legacy_path.as_posix()}?mode=ro"
        with sqlite3.connect(uri, uri=True) as legacy:
            tables = {
                row[0]
                for row in legacy.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            }
            if "rss_feed_state" not in tables:
                raise ValueError(f"Legacy RSS state has no rss_feed_state table: {legacy_path}")
            feed_rows = legacy.execute(
                """
                SELECT feed_key, last_checked_at, etag, last_modified
                FROM rss_feed_state
                """
            ).fetchall()
            host_rows = (
                legacy.execute("SELECT host, requested_at FROM rss_host_requests").fetchall()
                if "rss_host_requests" in tables
                else []
            )
        with sqlite3.connect(self.path) as connection:
            connection.executemany(
                """
                INSERT OR IGNORE INTO rss_feed_state
                    (feed_key, last_checked_at, etag, last_modified,
                     last_success_at, last_entry_count)
                VALUES (?, ?, ?, ?, ?, NULL)
                """,
                [
                    (key, checked, etag, modified, checked)
                    for key, checked, etag, modified in feed_rows
                ],
            )
            connection.executemany(
                "INSERT OR IGNORE INTO rss_host_requests (host, requested_at) VALUES (?, ?)",
                host_rows,
            )

    def get_feed(self, feed_key: str) -> _FeedState | None:
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                """
                SELECT last_checked_at, etag, last_modified, last_success_at, last_entry_count
                FROM rss_feed_state WHERE feed_key = ?
                """,
                (feed_key,),
            ).fetchone()
        if row is None:
            return None
        return _FeedState(
            last_checked_at=datetime.fromisoformat(row[0]).astimezone(UTC),
            etag=row[1],
            last_modified=row[2],
            last_success_at=(datetime.fromisoformat(row[3]).astimezone(UTC) if row[3] else None),
            last_entry_count=row[4],
        )

    def save_feed(
        self,
        feed_key: str,
        checked_at: datetime,
        etag: str | None,
        last_modified: str | None,
        *,
        last_success_at: datetime | None,
        last_entry_count: int | None,
    ) -> None:
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO rss_feed_state
                    (feed_key, last_checked_at, etag, last_modified, last_success_at, last_entry_count)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    feed_key,
                    checked_at.astimezone(UTC).isoformat(),
                    etag,
                    last_modified,
                    last_success_at.astimezone(UTC).isoformat() if last_success_at else None,
                    last_entry_count,
                ),
            )

    def wait_for_host(self, host: str, interval_seconds: float) -> None:
        if interval_seconds <= 0:
            return
        with sqlite3.connect(self.path) as connection:
            row = connection.execute(
                "SELECT requested_at FROM rss_host_requests WHERE host = ?",
                (host,),
            ).fetchone()
        if row is not None:
            delay = interval_seconds - (time.time() - float(row[0]))
            if delay > 0:
                time.sleep(delay)
        with sqlite3.connect(self.path) as connection:
            connection.execute(
                "INSERT OR REPLACE INTO rss_host_requests (host, requested_at) VALUES (?, ?)",
                (host, time.time()),
            )


class RssProvider(NewsProvider):
    """Read configured RSS/Atom feeds and return article metadata only."""

    def __init__(
        self,
        *,
        feeds_path: Path = DEFAULT_FEEDS_PATH,
        state_path: Path = DEFAULT_STATE_PATH,
        stocks: Sequence[Stock] | None = None,
        client: httpx.Client | None = None,
        feed_names: Sequence[str] | None = None,
        max_google_companies: int = 5,
        max_attempts: int = 3,
        retry_delay_seconds: float = 0.5,
        per_host_interval_seconds: float = 1.0,
    ) -> None:
        if max_google_companies < 1:
            raise ValueError("max_google_companies must be at least 1")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if retry_delay_seconds < 0 or per_host_interval_seconds < 0:
            raise ValueError("retry and host interval delays cannot be negative")

        self.feeds = _load_feeds(feeds_path)
        self.stocks = list(stocks) if stocks is not None else load_universe()
        self._stocks_by_ticker = {stock.ticker: stock for stock in self.stocks}
        self._tagger = EntityTagger(self.stocks)
        legacy_state = LEGACY_STATE_PATH if state_path == DEFAULT_STATE_PATH else None
        self._state = _RssStateStore(state_path, legacy_path=legacy_state)
        self._client = client or httpx.Client(timeout=httpx.Timeout(20.0))
        self._owns_client = client is None
        self._feed_names = list(feed_names) if feed_names is not None else None
        self.max_google_companies = max_google_companies
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds
        self.per_host_interval_seconds = per_host_interval_seconds
        self._robots_cache: dict[str, _RobotsPolicy] = {}
        self.last_run_stats: list[FeedIngestionStats] = []

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the HTTP client if this provider created it."""
        if self._owns_client:
            self._client.close()

    def fetch_news(
        self,
        query: NewsQuery,
        *,
        force: bool = False,
        until: date | None = None,
        all_items: bool = False,
    ) -> NewsFetchResult:
        """Fetch selected feeds, optionally returning all available matching entries."""
        items: list[NewsItem] = []
        skipped_feeds: list[str] = []
        self.last_run_stats = []
        seen_urls: set[str] = set()
        seen_titles: dict[str, list[datetime]] = defaultdict(list)
        requested_symbols = set(query.symbols)

        for feed in self._selected_feeds():
            if not feed.enabled:
                self.last_run_stats.append(
                    FeedIngestionStats(feed_name=feed.name, outcome="disabled")
                )
                continue
            if not feed.terms_checked:
                skipped_feeds.append(f"{feed.name}: terms_checked is false")
                self.last_run_stats.append(
                    FeedIngestionStats(feed_name=feed.name, outcome="terms_unchecked")
                )
                continue

            if feed.kind == "per_company":
                companies = [
                    stock
                    for stock in self.stocks
                    if not requested_symbols or stock.ticker in requested_symbols
                ][: self.max_google_companies]
                for stock in companies:
                    feed_url = _company_feed_url(feed, stock)
                    feed_key = f"{feed.name}:{stock.ticker}"
                    fetched, skipped, stats = self._fetch_one(
                        feed,
                        feed_url,
                        feed_key,
                        query,
                        pretagged_stock=stock,
                        force=force,
                        until=until,
                        seen_urls=seen_urls,
                        seen_titles=seen_titles,
                    )
                    items.extend(fetched)
                    self.last_run_stats.append(stats)
                    if skipped:
                        skipped_feeds.append(f"{feed.name} ({stock.ticker}): {skipped}")
            else:
                fetched, skipped, stats = self._fetch_one(
                    feed,
                    feed.url,
                    feed.name,
                    query,
                    force=force,
                    until=until,
                    seen_urls=seen_urls,
                    seen_titles=seen_titles,
                )
                items.extend(fetched)
                self.last_run_stats.append(stats)
                if skipped:
                    skipped_feeds.append(f"{feed.name}: {skipped}")

        for stats in self.last_run_stats:
            logger.info(
                "RSS feed %s: outcome=%s fetched_entries=%d parsed_entries=%d "
                "fetched_bytes=%d estimated_dates=%d dropped=%s stored=%d",
                stats.feed_name,
                stats.outcome,
                stats.fetched_entries,
                stats.parsed_entries,
                stats.fetched_bytes,
                stats.estimated_dates,
                stats.dropped_by_reason,
                stats.stored,
            )
        items.sort(key=lambda item: (item.published_at, item.uuid), reverse=True)
        return NewsFetchResult(
            items=items if all_items else items[: query.limit],
            skipped_feeds=skipped_feeds,
        )

    def check_feeds(self, *, stale_after_days: int = 7) -> list[FeedCheckReport]:
        """Check feed health and publication freshness without changing feed state."""
        if stale_after_days < 0:
            raise ValueError("stale_after_days cannot be negative")

        reports: list[FeedCheckReport] = []
        for feed in self._selected_feeds():
            stock = self.stocks[0] if feed.kind == "per_company" and self.stocks else None
            url = _company_feed_url(feed, stock) if stock is not None else feed.url
            policy = self._robots_policy(url)
            report = FeedCheckReport(
                feed_name=feed.name,
                url=url,
                final_url=url,
                enabled=feed.enabled,
                status="DISABLED" if not feed.enabled else "OK",
                robots_status=policy.status_code,
                robots_allowed=policy.allowed,
                robots_restriction=policy.restriction,
            )
            if not feed.enabled:
                reports.append(report)
                continue
            if not policy.allowed:
                report.status = "HTTP_ERROR"
                if policy.timed_out:
                    report.status = "TIMEOUT"
                report.error = policy.restriction or "robots.txt disallows this feed URL"
                reports.append(report)
                continue

            started = time.monotonic()
            try:
                response, final_url = self._request_feed(
                    url,
                    f"feed-check:{feed.name}",
                    feed.poll_interval_minutes,
                    conditional=False,
                    respect_poll_interval=False,
                    persist_state=False,
                )
            except RssFeedError as exc:
                report.status = "TIMEOUT" if exc.timed_out else "HTTP_ERROR"
                report.http_status = exc.status_code
                report.final_url = exc.final_url or url
                report.error = str(exc)
                report.response_time_ms = (time.monotonic() - started) * 1000
                reports.append(report)
                continue

            report.http_status = response.status_code
            report.final_url = final_url
            report.content_type = response.headers.get("content-type")
            report.response_time_ms = (time.monotonic() - started) * 1000
            if response.status_code == 304:
                report.status = "HTTP_ERROR"
                report.error = "Server returned 304 without a cached feed report"
                reports.append(report)
                continue

            parsed = _parse_feed_payload(response.content, response.headers)
            report.entry_count = len(parsed.entries)
            report.fields_present = _field_presence(parsed.entries)
            published_at = [
                value
                for entry in parsed.entries
                if (value := _entry_published_at(entry)) is not None
            ]
            if published_at:
                report.newest_published_at = max(published_at)
                report.oldest_published_at = min(published_at)
                report.newest_age_seconds = (
                    datetime.now(UTC) - report.newest_published_at
                ).total_seconds()
                report.stale = report.newest_age_seconds > stale_after_days * 86400
            report.sample_titles = [
                str(entry.get("title", "")).strip()
                for entry in parsed.entries[:3]
                if str(entry.get("title", "")).strip()
            ]
            report.bozo = bool(parsed.bozo)
            if parsed.bozo:
                report.status = "PARSE_ERROR"
                report.bozo_exception = str(parsed.bozo_exception)
                report.error = f"Feed parser rejected response: {parsed.bozo_exception}"
            elif not parsed.entries:
                report.status = "EMPTY"
            reports.append(report)
        return reports

    def _selected_feeds(self) -> list[RssFeed]:
        if self._feed_names is None:
            return self.feeds
        known = {feed.name for feed in self.feeds}
        unknown = set(self._feed_names) - known
        if unknown:
            raise ValueError(f"Unknown RSS feed names: {', '.join(sorted(unknown))}")
        return [feed for feed in self.feeds if feed.name in self._feed_names]

    def _fetch_one(
        self,
        feed: RssFeed,
        feed_url: str,
        feed_key: str,
        query: NewsQuery,
        *,
        pretagged_stock: Stock | None = None,
        force: bool,
        until: date | None,
        seen_urls: set[str],
        seen_titles: dict[str, list[datetime]],
    ) -> tuple[list[NewsItem], str | None, FeedIngestionStats]:
        prior_state = self._state.get_feed(feed_key)
        stats = FeedIngestionStats(
            feed_name=feed_key,
            first_fetch=prior_state is None or prior_state.last_success_at is None,
        )
        try:
            response, final_url = self._request_feed(
                feed_url,
                feed_key,
                feed.poll_interval_minutes,
                conditional=until is None,
                respect_poll_interval=not force,
            )
        except RssFeedError as exc:
            if "poll interval has not elapsed" in str(exc):
                stats.outcome = "poll_skipped"
                logger.info("RSS feed %s not requested: %s", feed_key, exc)
                return [], str(exc), stats
            stats.outcome = "timeout" if exc.timed_out else "http_error"
            stats.http_status = exc.status_code
            stats.error = str(exc)
            logger.error("RSS feed %s failed: %s", feed_key, exc)
            return [], str(exc), stats

        stats.http_status = response.status_code
        if response.status_code == 304:
            if prior_state is None:
                stats.outcome = "http_error"
                stats.error = "Received HTTP 304 without stored feed state"
                logger.error("RSS feed %s: %s", feed_key, stats.error)
                return [], stats.error, stats
            stats.outcome = "not_modified"
            logger.info("RSS feed %s: HTTP 304 Not Modified; no new entries", feed_key)
            return [], None, stats

        parsed = _parse_feed_payload(response.content, response.headers)
        stats.fetched_entries = len(parsed.entries)
        stats.fetched_bytes = len(response.content)
        stats.parsed_entries = len(parsed.entries)
        fetched_at = datetime.now(UTC)

        if parsed.bozo:
            stats.outcome = "parse_error"
            stats.error = f"Feed parser reported: {parsed.bozo_exception}"
            if not parsed.entries:
                self._save_successful_feed_state(
                    feed_key, response, fetched_at, len(parsed.entries), bounded=until is not None
                )
                logger.error("RSS feed %s: %s", feed_key, stats.error)
                return [], stats.error, stats
        elif not parsed.entries:
            stats.outcome = "empty_feed"
            stats.error = (
                "First successful fetch returned 0 parsed entries"
                if stats.first_fetch
                else "HTTP 200 response contained 0 parsed entries"
            )
            self._save_successful_feed_state(
                feed_key, response, fetched_at, len(parsed.entries), bounded=until is not None
            )
            logger.error("RSS feed %s: %s", feed_key, stats.error)
            return [], stats.error, stats
        else:
            stats.outcome = "ok"

        if stats.error:
            logger.error("RSS feed %s: %s", feed_key, stats.error)

        items: list[NewsItem] = []
        for entry in parsed.entries:
            title = str(entry.get("title", "")).strip()
            link = str(entry.get("link", "")).strip()
            published_at, date_estimated = _entry_published_at_or_estimated(entry, fetched_at)
            if not title or not link:
                _increment_drop(stats, "invalid_metadata")
                continue
            if date_estimated:
                stats.estimated_dates += 1
            local_date = published_at.astimezone(ZoneInfo("Europe/Paris")).date()
            if (until is not None and not query.published_after <= local_date <= until) or (
                until is None
                and not stats.first_fetch
                and published_at.date() < query.published_after
            ):
                _increment_drop(stats, "date_filter")
                continue

            url = urljoin(final_url, link)
            summary = _summary_text(str(entry.get("summary", "")))
            tags = self._tagger.tag(title, summary)
            tickers = list(tags.tickers)
            sectors = list(tags.sectors)
            if pretagged_stock is not None and pretagged_stock.ticker not in tickers:
                tickers.append(pretagged_stock.ticker)
                if pretagged_stock.sector not in sectors:
                    sectors.append(pretagged_stock.sector)

            normalized_url = normalize_news_url(url)
            duplicate_url = normalized_url in seen_urls
            seen_urls.add(normalized_url)
            if duplicate_url:
                _increment_drop(stats, "dedup_url")
            title_hash = normalize_news_title_hash(title)
            duplicate_title = False
            if not duplicate_url and title_hash:
                duplicate_title = any(
                    abs(published_at - existing_at) <= timedelta(hours=48)
                    for existing_at in seen_titles[title_hash]
                )
                if not duplicate_title:
                    seen_titles[title_hash].append(published_at)
            if duplicate_title:
                _increment_drop(stats, "dedup_title_hash")

            entities = [
                NewsEntity(
                    symbol=ticker,
                    name=self._stocks_by_ticker[ticker].name,
                )
                for ticker in tickers
            ]
            identifier = str(entry.get("id") or url)
            publisher = _publisher(entry, feed)
            items.append(
                NewsItem(
                    uuid=str(uuid5(NAMESPACE_URL, f"{feed.name}:{identifier}")),
                    title=title,
                    description=summary or None,
                    url=url,
                    source=feed.name,
                    publisher=publisher,
                    item_type="regulatory" if feed.kind == "regulatory" else "press",
                    language=feed.language,
                    published_at=published_at,
                    fetched_at=fetched_at,
                    date_estimated=date_estimated,
                    entities=entities,
                    tickers=tickers,
                    sectors=sectors,
                    themes=tags.themes,
                )
            )
            if not duplicate_url and not duplicate_title:
                stats.stored += 1

        self._save_successful_feed_state(
            feed_key, response, fetched_at, len(parsed.entries), bounded=until is not None
        )
        if stats.outcome == "ok" and stats.stored == 0:
            stats.outcome = "no_new_entries"
            logger.info("RSS feed %s: no new entries since the previous run", feed_key)
        return items, stats.error, stats

    def _save_successful_feed_state(
        self,
        feed_key: str,
        response: httpx.Response,
        checked_at: datetime,
        entry_count: int,
        *,
        bounded: bool = False,
    ) -> None:
        prior_state = self._state.get_feed(feed_key)
        if bounded:
            # Do not mark unseen entries as ingested or advance HTTP validators.
            self._state.save_feed(
                feed_key,
                checked_at,
                prior_state.etag if prior_state else None,
                prior_state.last_modified if prior_state else None,
                last_success_at=prior_state.last_success_at if prior_state else None,
                last_entry_count=prior_state.last_entry_count if prior_state else None,
            )
            return
        self._state.save_feed(
            feed_key,
            checked_at,
            response.headers.get("etag") or (prior_state.etag if prior_state else None),
            response.headers.get("last-modified")
            or (prior_state.last_modified if prior_state else None),
            last_success_at=checked_at,
            last_entry_count=entry_count,
        )

    def _request_feed(
        self,
        feed_url: str,
        feed_key: str,
        poll_interval_minutes: int,
        *,
        conditional: bool,
        respect_poll_interval: bool,
        persist_state: bool = True,
    ) -> tuple[httpx.Response, str]:
        state = self._state.get_feed(feed_key)
        now = datetime.now(UTC)
        if (
            respect_poll_interval
            and state is not None
            and now - state.last_checked_at < timedelta(minutes=poll_interval_minutes)
        ):
            raise RssFeedError(
                f"poll interval has not elapsed (every {poll_interval_minutes} minutes)"
            )

        headers = {"User-Agent": USER_AGENT}
        if conditional and state is not None:
            if state.etag:
                headers["If-None-Match"] = state.etag
            if state.last_modified:
                headers["If-Modified-Since"] = state.last_modified

        current_url = feed_url
        response: httpx.Response | None = None
        for attempt in range(1, self.max_attempts + 1):
            current_url = feed_url
            try:
                for redirect_count in range(6):
                    self._ensure_robots_allows(current_url)
                    host = urlsplit(current_url).hostname
                    if host is None:
                        raise RssFeedError(f"Invalid RSS feed URL: {current_url}")
                    self._state.wait_for_host(host, self.per_host_interval_seconds)
                    response = self._client.get(
                        current_url,
                        headers=headers,
                        follow_redirects=False,
                    )
                    if response.status_code not in REDIRECT_STATUS_CODES:
                        break
                    location = response.headers.get("location")
                    if not location:
                        raise RssFeedError(
                            "RSS feed redirect omitted the Location header",
                            final_url=current_url,
                        )
                    if redirect_count == 5:
                        raise RssFeedError(
                            "RSS feed exceeded the redirect limit",
                            final_url=current_url,
                        )
                    current_url = urljoin(current_url, location)
            except httpx.RequestError as exc:
                if attempt == self.max_attempts:
                    raise RssFeedError(
                        "RSS feed request failed after retries",
                        timed_out=isinstance(exc, httpx.TimeoutException),
                        final_url=current_url,
                    ) from exc
                logger.warning(
                    "RSS request failed (%s), attempt %d/%d",
                    type(exc).__name__,
                    attempt,
                    self.max_attempts,
                )
                time.sleep(self.retry_delay_seconds * (2 ** (attempt - 1)))
                continue

            if response is None:
                raise RssFeedError("RSS feed request did not return a response")
            if response.status_code in RETRY_STATUS_CODES or response.status_code >= 500:
                if attempt == self.max_attempts:
                    raise RssFeedError(
                        f"RSS feed returned HTTP {response.status_code} after retries",
                        status_code=response.status_code,
                        final_url=current_url,
                    )
                logger.warning(
                    "RSS feed returned HTTP %d, attempt %d/%d",
                    response.status_code,
                    attempt,
                    self.max_attempts,
                )
                time.sleep(self.retry_delay_seconds * (2 ** (attempt - 1)))
                continue
            if response.status_code != 304 and not response.is_success:
                raise RssFeedError(
                    f"RSS feed returned HTTP {response.status_code}",
                    status_code=response.status_code,
                    final_url=current_url,
                )

            if persist_state and response.status_code == 304 and state is not None:
                checked_at = datetime.now(UTC)
                self._state.save_feed(
                    feed_key,
                    checked_at,
                    response.headers.get("etag") or (state.etag if state else None),
                    response.headers.get("last-modified")
                    or (state.last_modified if state else None),
                    last_success_at=checked_at,
                    last_entry_count=state.last_entry_count if state else None,
                )
            return response, current_url

        raise RssFeedError("RSS feed request failed after retries")

    def _ensure_robots_allows(self, feed_url: str) -> None:
        policy = self._robots_policy(feed_url)
        if not policy.allowed:
            raise RssRobotsDisallowed(
                policy.restriction or f"robots.txt disallows fetching RSS feed: {feed_url}",
                timed_out=policy.timed_out,
                final_url=feed_url,
            )

    def _robots_policy(self, feed_url: str) -> _RobotsPolicy:
        parsed_url = urlsplit(feed_url)
        origin = urlunsplit((parsed_url.scheme, parsed_url.netloc, "", "", ""))
        cached = self._robots_cache.get(origin)
        if cached is not None:
            return cached

        robots_url = urlunsplit((parsed_url.scheme, parsed_url.netloc, "/robots.txt", "", ""))
        host = parsed_url.hostname
        if host is None:
            return _RobotsPolicy(0, False, f"Invalid feed URL: {feed_url}")
        self._state.wait_for_host(host, self.per_host_interval_seconds)
        try:
            response = self._client.get(
                robots_url,
                headers={"User-Agent": USER_AGENT},
                follow_redirects=True,
            )
        except httpx.RequestError as exc:
            policy = _RobotsPolicy(
                0,
                False,
                f"Could not verify robots.txt for {origin}: {type(exc).__name__}",
                isinstance(exc, httpx.TimeoutException),
            )
            self._robots_cache[origin] = policy
            return policy

        if response.status_code == 404:
            policy = _RobotsPolicy(404, True)
        elif not response.is_success:
            policy = _RobotsPolicy(
                response.status_code,
                False,
                f"Could not verify robots.txt for {origin}: HTTP {response.status_code}",
            )
        else:
            parser = RobotFileParser(robots_url)
            parser.parse(response.text.splitlines())
            allowed = parser.can_fetch(USER_AGENT, feed_url)
            policy = _RobotsPolicy(
                response.status_code,
                allowed,
                None if allowed else f"robots.txt disallows this feed path: {feed_url}",
            )
        self._robots_cache[origin] = policy
        return policy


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
    names = [feed.name for feed in feeds]
    if len(names) != len(set(names)):
        raise ValueError("RSS feed names must be unique")
    return feeds


def load_configured_feeds(path: Path = DEFAULT_FEEDS_PATH) -> list[RssFeed]:
    """Load and validate the RSS feed configuration."""
    return _load_feeds(path)


def _company_feed_url(feed: RssFeed, stock: Stock) -> str:
    query_name = stock.name
    if stock.exclude_patterns and stock.aliases and len(stock.aliases[0]) > len(stock.name):
        query_name = stock.aliases[0]
    query = quote_plus(f'"{query_name}" when:1d')
    return feed.url.format(query=query)


def _parse_feed_payload(
    payload: bytes,
    headers: Mapping[str, str],
) -> feedparser.FeedParserDict:
    parsed = feedparser.parse(payload, response_headers=dict(headers))
    return parsed


def _field_presence(entries: Sequence[Mapping[str, object]]) -> dict[str, int]:
    fields = {
        "title": lambda entry: bool(str(entry.get("title", "")).strip()),
        "link": lambda entry: bool(str(entry.get("link", "")).strip()),
        "published": lambda entry: bool(entry.get("published") or entry.get("updated")),
        "summary": lambda entry: bool(entry.get("summary")),
        "guid": lambda entry: bool(entry.get("id") or entry.get("guid")),
        "source": lambda entry: bool(entry.get("source")),
    }
    return {
        field: sum(1 for entry in entries if predicate(entry))
        for field, predicate in fields.items()
    }


def _entry_published_at(entry: Mapping[str, object]) -> datetime | None:
    for raw_key, parsed_key in (
        ("published", "published_parsed"),
        ("updated", "updated_parsed"),
    ):
        parsed = entry.get(parsed_key)
        if isinstance(parsed, struct_time):
            try:
                return datetime(
                    parsed.tm_year,
                    parsed.tm_mon,
                    parsed.tm_mday,
                    parsed.tm_hour,
                    parsed.tm_min,
                    parsed.tm_sec,
                    tzinfo=UTC,
                )
            except ValueError:
                pass
        raw_value = entry.get(raw_key)
        if not isinstance(raw_value, str) or not raw_value.strip():
            continue
        try:
            value = email.utils.parsedate_to_datetime(raw_value)
        except (OverflowError, TypeError, ValueError):
            value = None
        if value is None:
            try:
                value = datetime.fromisoformat(raw_value)
            except ValueError:
                continue
        if value.tzinfo is None or value.utcoffset() is None:
            value = value.replace(tzinfo=UTC)
        return value.astimezone(UTC)
    return None


def _entry_published_at_or_estimated(
    entry: Mapping[str, object],
    fetched_at: datetime,
) -> tuple[datetime, bool]:
    published_at = _entry_published_at(entry)
    if published_at is not None:
        return published_at, False
    return fetched_at.astimezone(UTC), True


def _increment_drop(stats: FeedIngestionStats, reason: str) -> None:
    stats.dropped_by_reason[reason] = stats.dropped_by_reason.get(reason, 0) + 1


def _publisher(entry: Mapping[str, object], feed: RssFeed) -> str | None:
    source = entry.get("source")
    if isinstance(source, Mapping):
        source_title = source.get("title")
        if source_title:
            return str(source_title).strip() or None

    if feed.name.startswith("easybourse"):
        categories = entry.get("tags", [])
        category_text = " ".join(
            str(category.get("term", ""))
            for category in categories
            if isinstance(category, Mapping)
        )
        text = " ".join(
            str(value)
            for value in (entry.get("title"), entry.get("summary"), category_text)
            if value
        )
        for publisher in UPSTREAM_PUBLISHERS:
            if re.search(rf"(?<!\w){re.escape(publisher)}(?!\w)", text, re.IGNORECASE):
                return publisher
    return None


def _summary_text(value: str) -> str:
    extractor = _TextExtractor()
    extractor.feed(html.unescape(value))
    return re.sub(r"\s+", " ", " ".join(extractor.parts)).strip()
