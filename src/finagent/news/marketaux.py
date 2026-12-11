"""Marketaux API client with retries, raw response capture, and a daily request cap."""

from __future__ import annotations

import logging
import os
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self

import httpx

from finagent.news.base import (
    MarketauxEntity,
    NewsFetchResult,
    NewsItem,
    NewsProvider,
    NewsQuery,
)
from finagent.news.storage import save_raw_response

BASE_URL = "https://api.marketaux.com/v1"
MAX_DAILY_REQUESTS = 100
DEFAULT_NEWS_LIMIT = 25
DEFAULT_RAW_DIRECTORY = Path("data/raw/news")
logger = logging.getLogger(__name__)


class MarketauxLimitReached(RuntimeError):
    """A provider quota or local safety limit prevented another request."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        quota_remaining: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.quota_remaining = quota_remaining


class _DailyRequestBudget:
    def __init__(self, path: Path) -> None:
        self.path = path

    def reserve(self) -> int:
        """Atomically reserve one UTC-day request slot across processes."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        today = datetime.now(UTC).date().isoformat()
        with sqlite3.connect(self.path, timeout=30) as connection:
            connection.execute(
                "CREATE TABLE IF NOT EXISTS marketaux_daily_usage "
                "(utc_date TEXT PRIMARY KEY, request_count INTEGER NOT NULL)"
            )
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT request_count FROM marketaux_daily_usage WHERE utc_date = ?",
                (today,),
            ).fetchone()
            request_count = int(row[0]) if row else 0
            if request_count >= MAX_DAILY_REQUESTS:
                connection.rollback()
                raise MarketauxLimitReached(
                    f"Local safety cap of {MAX_DAILY_REQUESTS} Marketaux requests per UTC day reached",
                    quota_remaining=0,
                )
            request_count += 1
            connection.execute(
                "INSERT INTO marketaux_daily_usage (utc_date, request_count) VALUES (?, ?) "
                "ON CONFLICT(utc_date) DO UPDATE SET request_count = excluded.request_count",
                (today, request_count),
            )
            connection.commit()
        return MAX_DAILY_REQUESTS - request_count


class MarketauxProvider(NewsProvider):
    """Fetch Marketaux financial news and search its supported entities."""

    def __init__(
        self,
        api_key: str | None = None,
        *,
        client: httpx.Client | None = None,
        raw_directory: Path = DEFAULT_RAW_DIRECTORY,
        request_ledger_path: Path | None = None,
        max_attempts: int = 3,
        retry_delay_seconds: float = 0.5,
    ) -> None:
        self.api_key = api_key or os.environ.get("MARKETAUX_API_KEY")
        if not self.api_key:
            raise ValueError("Set MARKETAUX_API_KEY in the environment before using Marketaux")
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if retry_delay_seconds < 0:
            raise ValueError("retry_delay_seconds cannot be negative")

        self.raw_directory = raw_directory
        self._budget = _DailyRequestBudget(
            request_ledger_path or raw_directory / ".marketaux-usage.sqlite3"
        )
        self._client = client or httpx.Client(timeout=httpx.Timeout(20.0))
        self._owns_client = client is None
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the HTTP client if this provider created it."""
        if self._owns_client:
            self._client.close()

    def fetch_news(self, query: NewsQuery) -> NewsFetchResult:
        """Fetch and normalize news pages until complete or a request limit is reached."""
        if not query.symbols:
            raise ValueError("At least one Marketaux symbol is required")

        items: list[NewsItem] = []
        page = 1
        quota_remaining: int | None = None
        while True:
            try:
                payload, quota_remaining = self._get_json(
                    "news/all",
                    {
                        "symbols": ",".join(dict.fromkeys(query.symbols)),
                        "language": query.language,
                        "published_after": query.published_after.isoformat(),
                        "limit": query.limit,
                        "page": page,
                    },
                )
            except MarketauxLimitReached as exc:
                return NewsFetchResult(
                    items=items,
                    stopped_reason=str(exc),
                    quota_remaining=exc.quota_remaining,
                )

            data = payload.get("data")
            meta = payload.get("meta")
            if not isinstance(data, list) or not isinstance(meta, dict):
                raise TypeError("Marketaux news response must contain data[] and meta objects")

            fetched_at = datetime.now(UTC)
            items.extend(
                NewsItem.model_validate({**item, "fetched_at": fetched_at}) for item in data
            )
            returned = meta.get("returned", len(data))
            if not isinstance(returned, int):
                raise TypeError("Marketaux news response meta.returned must be an integer")
            if returned < query.limit or not data:
                break
            page += 1

        return NewsFetchResult(items=items, quota_remaining=quota_remaining)

    def search_entities(
        self,
        company_name: str,
        country: str = "fr",
    ) -> list[MarketauxEntity]:
        """Search Marketaux entities by a company name and preserve returned symbols."""
        if not company_name.strip():
            raise ValueError("company_name cannot be empty")
        payload, _ = self._get_json(
            "entity/search",
            {"search": company_name, "country": country, "page": 1},
        )
        data = payload.get("data")
        if not isinstance(data, list):
            raise TypeError("Marketaux entity-search response must contain a data[] array")
        return [MarketauxEntity.model_validate(entity) for entity in data]

    def _get_json(
        self,
        endpoint: str,
        params: dict[str, str | int],
    ) -> tuple[dict[str, Any], int]:
        last_error: str | None = None
        for attempt in range(1, self.max_attempts + 1):
            local_remaining = self._budget.reserve()
            try:
                response = self._client.get(
                    f"{BASE_URL}/{endpoint}",
                    params={**params, "api_token": self.api_key},
                )
            except httpx.RequestError as exc:
                last_error = type(exc).__name__
                logger.warning(
                    "Marketaux %s request failed (%s), attempt %d/%d",
                    endpoint,
                    last_error,
                    attempt,
                    self.max_attempts,
                )
                if attempt == self.max_attempts:
                    raise RuntimeError(
                        f"Marketaux {endpoint} request failed after retries"
                    ) from None
                time.sleep(self.retry_delay_seconds * (2 ** (attempt - 1)))
                continue

            api_remaining = _remaining_quota(response.headers)
            logger.info(
                "Marketaux quota remaining: API=%s; local daily budget=%d",
                api_remaining if api_remaining is not None else "not reported",
                local_remaining,
            )

            try:
                payload = response.json()
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                save_raw_response(payload, self.raw_directory, endpoint)

            if response.status_code in {402, 429}:
                logger.warning(
                    "Marketaux stopped with HTTP %d; quota remaining: API=%s; local daily budget=%d",
                    response.status_code,
                    api_remaining if api_remaining is not None else "not reported",
                    local_remaining,
                )
                raise MarketauxLimitReached(
                    f"Marketaux stopped requests with HTTP {response.status_code}",
                    status_code=response.status_code,
                    quota_remaining=api_remaining,
                )

            if response.status_code >= 500 or response.status_code in {408, 425}:
                if attempt == self.max_attempts:
                    raise RuntimeError(
                        f"Marketaux returned HTTP {response.status_code} after retries"
                    )
                logger.warning(
                    "Marketaux returned HTTP %d for %s, attempt %d/%d",
                    response.status_code,
                    endpoint,
                    attempt,
                    self.max_attempts,
                )
                time.sleep(self.retry_delay_seconds * (2 ** (attempt - 1)))
                continue

            if response.is_error:
                raise RuntimeError(f"Marketaux returned HTTP {response.status_code} for {endpoint}")
            if not isinstance(payload, dict):
                raise TypeError(f"Marketaux {endpoint} response must be a JSON object")
            return payload, local_remaining

        raise RuntimeError(f"Marketaux {endpoint} request failed: {last_error or 'unknown error'}")


def _remaining_quota(headers: httpx.Headers) -> int | None:
    for header in ("x-ratelimit-remaining", "ratelimit-remaining", "x-rate-limit-remaining"):
        value = headers.get(header)
        if value is not None:
            try:
                return int(value)
            except ValueError:
                logger.warning("Marketaux returned a non-integer %s header", header)
    return None
