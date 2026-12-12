"""Models and interfaces for financial news providers."""

from datetime import UTC, date, datetime
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator


class NewsEntity(BaseModel):
    """A company or other entity mentioned in a news item."""

    model_config = ConfigDict(frozen=True)

    symbol: str = Field(min_length=1)
    name: str = Field(min_length=1)
    sentiment_score: float | None = None


class NewsTags(BaseModel):
    """Local enrichment labels assigned to a news item."""

    tickers: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)


class NewsItem(BaseModel):
    """Metadata for a news article; article body text is intentionally excluded."""

    model_config = ConfigDict(frozen=True)

    uuid: str = Field(min_length=1)
    title: str
    description: str | None = None
    url: str = Field(min_length=1)
    source: str = Field(min_length=1)
    publisher: str | None = None
    item_type: Literal["press", "regulatory"] = "press"
    language: str = Field(min_length=1)
    published_at: datetime
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    date_estimated: bool = False
    entities: list[NewsEntity] = Field(default_factory=list)
    tickers: list[str] = Field(default_factory=list)
    sectors: list[str] = Field(default_factory=list)
    themes: list[str] = Field(default_factory=list)
    duplicate_sources: list[str] = Field(default_factory=list)

    @field_validator("published_at", "fetched_at")
    @classmethod
    def require_timezone_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("timestamps must be timezone-aware")
        return value


class NewsQuery(BaseModel):
    """Provider-neutral query for news metadata."""

    published_after: date
    symbols: list[str] = Field(default_factory=list)
    language: str = Field(default="en", min_length=2)
    limit: int = Field(default=25, ge=1, le=100)


class MarketauxEntity(BaseModel):
    """An entity match returned by the Marketaux entity search endpoint."""

    model_config = ConfigDict(frozen=True)

    symbol: str = Field(min_length=1)
    name: str = Field(min_length=1)
    type: str | None = None
    exchange: str | None = None
    exchange_long: str | None = None
    country: str | None = None
    isin: str | None = None


class NewsFetchResult(BaseModel):
    """Collected news plus an optional reason pagination stopped early."""

    items: list[NewsItem]
    stopped_reason: str | None = None
    quota_remaining: int | None = None
    skipped_feeds: list[str] = Field(default_factory=list)


class NewsProvider(Protocol):
    """Fetch normalized news without coupling business logic to a provider."""

    def fetch_news(self, query: NewsQuery) -> NewsFetchResult:
        """Fetch news published on or after the requested date."""
