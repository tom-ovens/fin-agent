"""Pure data quality checks for normalized price and news data."""

import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Literal

import pandas as pd
from pydantic import BaseModel

from finagent.news.storage import normalize_news_title_hash, normalize_news_url

PRICE_COLUMNS = ("ticker", "date", "open", "high", "low", "close", "volume")
NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume")
NEWS_REQUIRED_COLUMNS = ("title", "url", "published_at")


class ValidationIssue(BaseModel):
    """A single validation finding."""

    code: str
    message: str
    severity: Literal["error", "warning"]


class ValidationReport(BaseModel):
    """Results from validating a price or news dataset."""

    issues: list[ValidationIssue]

    @property
    def is_valid(self) -> bool:
        """Whether the dataset has no error-level issues."""
        return not any(issue.severity == "error" for issue in self.issues)


def validate_prices(
    prices: pd.DataFrame,
    universe_tickers: Sequence[str],
    max_business_day_gap: int = 5,
) -> ValidationReport:
    """Check price schema, values, uniqueness, universe coverage, and date gaps."""
    if max_business_day_gap < 0:
        raise ValueError("max_business_day_gap cannot be negative")

    issues: list[ValidationIssue] = []
    missing_columns = set(PRICE_COLUMNS) - set(prices.columns)
    if missing_columns:
        issues.append(
            ValidationIssue(
                code="missing_columns",
                message=f"Missing required columns: {', '.join(sorted(missing_columns))}",
                severity="error",
            )
        )
        return ValidationReport(issues=issues)

    if prices.empty:
        issues.append(
            ValidationIssue(
                code="empty_prices",
                message="Price dataset contains no rows",
                severity="error",
            )
        )

    duplicate_rows = prices.duplicated(subset=["ticker", "date"], keep=False)
    if duplicate_rows.any():
        issues.append(
            ValidationIssue(
                code="duplicate_ticker_date",
                message=f"Found {int(duplicate_rows.sum())} rows with duplicate ticker/date keys",
                severity="error",
            )
        )

    for column in NUMERIC_COLUMNS:
        numeric_values = pd.to_numeric(prices[column], errors="coerce")
        invalid_values = numeric_values.isna()
        if invalid_values.any():
            issues.append(
                ValidationIssue(
                    code="invalid_price_values",
                    message=f"Column '{column}' contains {int(invalid_values.sum())} missing or non-numeric values",
                    severity="error",
                )
            )
        negative_values = numeric_values < 0
        if negative_values.any():
            issues.append(
                ValidationIssue(
                    code="negative_price_values",
                    message=f"Column '{column}' contains {int(negative_values.sum())} negative values",
                    severity="error",
                )
            )

    present_tickers = set(prices["ticker"].dropna().astype(str))
    missing_tickers = set(universe_tickers) - present_tickers
    if missing_tickers:
        issues.append(
            ValidationIssue(
                code="missing_universe_tickers",
                message=f"No price rows found for tickers: {', '.join(sorted(missing_tickers))}",
                severity="error",
            )
        )

    parsed_dates = pd.to_datetime(prices["date"], errors="coerce")
    invalid_dates = parsed_dates.isna()
    if invalid_dates.any():
        issues.append(
            ValidationIssue(
                code="invalid_dates",
                message=f"Found {int(invalid_dates.sum())} rows with invalid dates",
                severity="error",
            )
        )

    valid_rows = prices.loc[~invalid_dates, ["ticker"]].copy()
    valid_rows["date"] = parsed_dates.loc[~invalid_dates].dt.date
    for ticker, group in valid_rows.groupby("ticker"):
        dates = sorted(group["date"].unique())
        for previous, current in pairwise(dates):
            missing_business_days = len(
                pd.bdate_range(previous + timedelta(days=1), current - timedelta(days=1))
            )
            if missing_business_days > max_business_day_gap:
                issues.append(
                    ValidationIssue(
                        code="large_business_day_gap",
                        message=(
                            f"Ticker {ticker} has {missing_business_days} missing business days "
                            f"between {previous} and {current}"
                        ),
                        severity="warning",
                    )
                )

    return ValidationReport(issues=issues)


def validate_news(
    news: pd.DataFrame,
    now: datetime | None = None,
) -> ValidationReport:
    """Check news titles, publication times, and normalized duplicate keys."""
    missing_columns = set(NEWS_REQUIRED_COLUMNS) - set(news.columns)
    if missing_columns:
        return ValidationReport(
            issues=[
                ValidationIssue(
                    code="missing_news_columns",
                    message=f"Missing required news columns: {', '.join(sorted(missing_columns))}",
                    severity="error",
                )
            ]
        )

    issues: list[ValidationIssue] = []
    empty_titles = news["title"].isna() | news["title"].astype(str).str.strip().eq("")
    if empty_titles.any():
        issues.append(
            ValidationIssue(
                code="empty_news_title",
                message=f"Found {int(empty_titles.sum())} news items with an empty title",
                severity="error",
            )
        )

    parsed_times = pd.to_datetime(news["published_at"], errors="coerce", utc=True)
    invalid_times = parsed_times.isna()
    if invalid_times.any():
        issues.append(
            ValidationIssue(
                code="invalid_news_published_at",
                message=f"Found {int(invalid_times.sum())} news items with an invalid publication time",
                severity="error",
            )
        )
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    current_time_utc = pd.Timestamp(current_time).tz_convert("UTC")
    future_times = parsed_times.notna() & (parsed_times > current_time_utc)
    if future_times.any():
        issues.append(
            ValidationIssue(
                code="future_news_published_at",
                message=f"Found {int(future_times.sum())} news items published in the future",
                severity="error",
            )
        )

    normalized_urls: list[str | None] = []
    invalid_urls = 0
    for url in news["url"]:
        try:
            normalized_url = normalize_news_url(str(url)) if pd.notna(url) else None
        except ValueError:
            normalized_url = None
        normalized_urls.append(normalized_url)
        if normalized_url is None:
            invalid_urls += 1

    if invalid_urls:
        issues.append(
            ValidationIssue(
                code="invalid_news_url",
                message=f"Found {invalid_urls} news items with an invalid or empty URL",
                severity="error",
            )
        )

    valid_urls = pd.Series([url for url in normalized_urls if url is not None], dtype="string")
    duplicate_count = int(valid_urls.duplicated(keep=False).sum())
    if duplicate_count:
        issues.append(
            ValidationIssue(
                code="duplicate_news_url",
                message=f"Found {duplicate_count} news items with duplicate normalized URLs",
                severity="error",
            )
        )

    title_hashes = pd.Series(
        [
            normalize_news_title_hash(str(title)) if pd.notna(title) else None
            for title in news["title"]
        ],
        dtype="string",
    )
    non_empty_hashes = title_hashes.dropna()
    duplicate_titles = int(non_empty_hashes.duplicated(keep=False).sum())
    if duplicate_titles:
        issues.append(
            ValidationIssue(
                code="duplicate_news_title",
                message=f"Found {duplicate_titles} news items with duplicate normalized titles",
                severity="error",
            )
        )

    return ValidationReport(issues=issues)


def normalize_company_name(name: str) -> str:
    """Normalize names only for conservative exact-match symbol resolution."""
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()
    words = re.findall(r"[a-z0-9]+", ascii_name)
    legal_suffixes = (
        ("societe", "en", "commandite", "par", "actions"),
        ("societe", "anonyme"),
        ("societe", "europeenne"),
        ("limited", "liability", "company"),
        ("limited",),
        ("ltd",),
        ("inc",),
        ("plc",),
        ("sarl",),
        ("sas",),
        ("spa",),
        ("sa",),
        ("se",),
        ("nv",),
        ("ag",),
    )
    while words:
        suffix = next(
            (suffix for suffix in legal_suffixes if tuple(words[-len(suffix) :]) == suffix),
            None,
        )
        if suffix is None:
            break
        del words[-len(suffix) :]
    return "".join(words)
