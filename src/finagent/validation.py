"""Pure data quality checks for normalized price and news data."""

import json
import math
import re
import unicodedata
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from itertools import pairwise
from typing import Literal

import pandas as pd
from pydantic import BaseModel

from finagent.facts.models import has_dimensions
from finagent.news.base import NewsEntity
from finagent.news.storage import normalize_news_title_hash, normalize_news_url
from finagent.universe import Stock

PRICE_COLUMNS = ("ticker", "date", "open", "high", "low", "close", "volume")
FACTOR_PRICE_COLUMNS = ("factor", "date", "open", "high", "low", "close", "volume")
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


class NewsCoverageReport(BaseModel):
    """Canonical news item counts over the trailing seven-day window."""

    since: datetime
    per_ticker: dict[str, int]
    per_feed: dict[str, int]
    no_ticker_count: int
    no_ticker_share: float
    duplicate_items: int
    zero_feeds: list[str]


class FilingTickerCoverage(BaseModel):
    """Filing counts and explicit coverage state for one universe ticker."""

    ticker: str
    coverage_status: str
    filings_by_type: dict[str, int]
    last_published_at: datetime | None
    note: str | None = None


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


def validate_factor_prices(
    prices: pd.DataFrame,
    factor_names: Sequence[str],
) -> ValidationReport:
    """Check factor schema, values, uniqueness, and configured-factor coverage."""
    issues: list[ValidationIssue] = []
    missing_columns = set(FACTOR_PRICE_COLUMNS) - set(prices.columns)
    if missing_columns:
        return ValidationReport(
            issues=[
                ValidationIssue(
                    code="missing_factor_columns",
                    message=f"Missing required columns: {', '.join(sorted(missing_columns))}",
                    severity="error",
                )
            ]
        )
    if prices.empty:
        issues.append(
            ValidationIssue(
                code="empty_factor_prices",
                message="Factor dataset contains no rows",
                severity="error",
            )
        )
        return ValidationReport(issues=issues)

    duplicate_rows = prices.duplicated(subset=["factor", "date"], keep=False)
    if duplicate_rows.any():
        issues.append(
            ValidationIssue(
                code="duplicate_factor_date",
                message=f"Found {int(duplicate_rows.sum())} rows with duplicate factor/date keys",
                severity="error",
            )
        )
    present_factors = set(prices["factor"].dropna().astype(str))
    missing_factors = set(factor_names) - present_factors
    if missing_factors:
        issues.append(
            ValidationIssue(
                code="missing_factors",
                message=f"No rows found for factors: {', '.join(sorted(missing_factors))}",
                severity="error",
            )
        )

    for column in NUMERIC_COLUMNS:
        values = pd.to_numeric(prices[column], errors="coerce")
        invalid_values = ~values.map(math.isfinite)
        if invalid_values.any():
            issues.append(
                ValidationIssue(
                    code="invalid_factor_values",
                    message=f"Column '{column}' contains {int(invalid_values.sum())} missing values",
                    severity="error",
                )
            )
        if column == "volume" and values.lt(0).any():
            issues.append(
                ValidationIssue(
                    code="negative_factor_volume",
                    message=f"Column '{column}' contains negative values",
                    severity="error",
                )
            )

    parsed_dates = pd.to_datetime(prices["date"], errors="coerce")
    if parsed_dates.isna().any():
        issues.append(
            ValidationIssue(
                code="invalid_factor_dates",
                message=f"Found {int(parsed_dates.isna().sum())} rows with invalid dates",
                severity="error",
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

    title_hashes = [
        normalize_news_title_hash(str(title)) if pd.notna(title) else None
        for title in news["title"]
    ]
    rows_by_title: dict[str, list[int]] = {}
    for index, title_hash in enumerate(title_hashes):
        if title_hash is not None and pd.notna(parsed_times.iloc[index]):
            rows_by_title.setdefault(title_hash, []).append(index)

    duplicate_title_indexes: set[int] = set()
    for indexes in rows_by_title.values():
        anchors: list[int] = []
        for index in sorted(indexes, key=lambda row_index: parsed_times.iloc[row_index]):
            published_at = parsed_times.iloc[index]
            matching_anchor = next(
                (
                    anchor
                    for anchor in anchors
                    if published_at - parsed_times.iloc[anchor] <= pd.Timedelta(hours=48)
                ),
                None,
            )
            if matching_anchor is None:
                anchors.append(index)
            else:
                duplicate_title_indexes.update({matching_anchor, index})

    duplicate_titles = len(duplicate_title_indexes)
    if duplicate_titles:
        issues.append(
            ValidationIssue(
                code="duplicate_news_title",
                message=f"Found {duplicate_titles} news items with duplicate normalized titles",
                severity="error",
            )
        )

    return ValidationReport(issues=issues)


def validate_filings(
    filings: pd.DataFrame,
    chunks: pd.DataFrame,
    universe: Sequence[Stock],
) -> ValidationReport:
    """Validate filing identity, universe membership, approval, and page references."""
    required_filing_columns = {
        "dissemination_code",
        "uin",
        "isin",
        "ticker",
        "doc_type",
        "published_at",
    }
    missing_filing_columns = required_filing_columns - set(filings.columns)
    if missing_filing_columns:
        return ValidationReport(
            issues=[
                ValidationIssue(
                    code="missing_filing_columns",
                    message=(
                        "Missing required filing columns: "
                        f"{', '.join(sorted(missing_filing_columns))}"
                    ),
                    severity="error",
                )
            ]
        )

    issues: list[ValidationIssue] = []
    duplicate_filings = filings.duplicated(
        subset=["dissemination_code", "uin"],
        keep=False,
    )
    if duplicate_filings.any():
        issues.append(
            ValidationIssue(
                code="duplicate_filing_identity",
                message=(
                    "Found "
                    f"{int(duplicate_filings.sum())} filings with duplicate dissemination-code/UIN keys"
                ),
                severity="error",
            )
        )
    if "content_hash" in filings.columns:
        content_hashes = filings["content_hash"].dropna().astype(str)
        content_hashes = content_hashes[content_hashes.str.strip().ne("")]
        duplicate_content = content_hashes.duplicated(keep=False)
        if duplicate_content.any():
            issues.append(
                ValidationIssue(
                    code="duplicate_filing_content",
                    message=(
                        f"Found {int(duplicate_content.sum())} filings sharing attachment "
                        "content hashes; filing identities and corrections remain separate"
                    ),
                    severity="warning",
                )
            )

    stocks_by_isin = {stock.isin: stock for stock in universe}
    unknown_isins = filings["isin"].isna() | ~filings["isin"].astype(str).isin(stocks_by_isin)
    if unknown_isins.any():
        issues.append(
            ValidationIssue(
                code="filing_isin_not_in_universe",
                message=f"Found {int(unknown_isins.sum())} filings whose ISIN is missing from the universe",
                severity="error",
            )
        )

    unapproved = []
    for row in filings.loc[~unknown_isins].itertuples(index=False):
        stock = stocks_by_isin[str(row.isin)]
        if stock.filings_coverage != "amf_verified":
            unapproved.append(stock.ticker)
    if unapproved:
        issues.append(
            ValidationIssue(
                code="unapproved_filing_issuer",
                message=(
                    "Filings exist for issuers not marked amf_verified: "
                    f"{', '.join(sorted(set(unapproved)))}"
                ),
                severity="error",
            )
        )

    chunk_columns = {"filing_id", "page_number"}
    missing_chunk_columns = chunk_columns - set(chunks.columns)
    if chunks.empty and not missing_chunk_columns:
        return ValidationReport(issues=issues)
    if missing_chunk_columns:
        issues.append(
            ValidationIssue(
                code="missing_filing_chunk_columns",
                message=(
                    "Missing required filing chunk columns: "
                    f"{', '.join(sorted(missing_chunk_columns))}"
                ),
                severity="error",
            )
        )
        return ValidationReport(issues=issues)

    parsed_pages = pd.to_numeric(chunks["page_number"], errors="coerce")
    invalid_pages = parsed_pages.isna() | parsed_pages.lt(1)
    if invalid_pages.any():
        issues.append(
            ValidationIssue(
                code="invalid_filing_page_number",
                message=f"Found {int(invalid_pages.sum())} chunks without a positive page number",
                severity="error",
            )
        )
    if "filing_id" in filings.columns:
        known_ids = set(filings["filing_id"].dropna().astype(str))
        orphan_chunks = ~chunks["filing_id"].astype(str).isin(known_ids)
        if orphan_chunks.any():
            issues.append(
                ValidationIssue(
                    code="orphan_filing_chunk",
                    message=f"Found {int(orphan_chunks.sum())} chunks without filing metadata",
                    severity="error",
                )
            )
    return ValidationReport(issues=issues)


def filings_coverage_report(
    filings: pd.DataFrame,
    universe: Sequence[Stock],
) -> list[FilingTickerCoverage]:
    """Report filing counts and dates for every ticker, including unserved sources."""
    report: list[FilingTickerCoverage] = []
    for stock in universe:
        rows = (
            filings.loc[filings["isin"].astype(str) == stock.isin] if "isin" in filings else filings
        )
        counts = (
            {
                str(doc_type): int(count)
                for doc_type, count in rows["doc_type"].value_counts().items()
            }
            if "doc_type" in rows
            else {}
        )
        last_published_at = None
        if "published_at" in rows and not rows.empty:
            published = pd.to_datetime(rows["published_at"], errors="coerce", utc=True).dropna()
            if not published.empty:
                last_published_at = published.max().to_pydatetime()

        coverage_status = getattr(stock, "filings_coverage", "amf_unverified")
        if coverage_status == "ir_only":
            status = "not covered (IR-only)"
        elif coverage_status == "amf_unverified":
            status = "not covered (AMF unverified)"
        elif not counts:
            status = "no filings"
        else:
            status = "covered"
        report.append(
            FilingTickerCoverage(
                ticker=stock.ticker,
                coverage_status=status,
                filings_by_type=counts,
                last_published_at=last_published_at,
                note=getattr(stock, "reconciliation_note", None),
            )
        )
    return report


def news_coverage_report(
    news: pd.DataFrame,
    universe_tickers: Sequence[str],
    now: datetime | None = None,
    feed_names: Sequence[str] = (),
) -> NewsCoverageReport:
    """Count canonical articles per ticker and feed over the last seven days."""
    current_time = now or datetime.now(UTC)
    if current_time.tzinfo is None or current_time.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    current_time = current_time.astimezone(UTC)
    since = current_time - timedelta(days=7)
    per_ticker = dict.fromkeys(universe_tickers, 0)
    per_feed = dict.fromkeys(feed_names, 0)
    no_ticker_count = 0
    duplicate_items = 0
    article_count = 0
    if news.empty or "published_at" not in news.columns:
        return NewsCoverageReport(
            since=since,
            per_ticker=per_ticker,
            per_feed=per_feed,
            no_ticker_count=no_ticker_count,
            no_ticker_share=0.0,
            duplicate_items=duplicate_items,
            zero_feeds=list(per_feed),
        )

    published_times = pd.to_datetime(news["published_at"], errors="coerce", utc=True)
    for index, published_at in enumerate(published_times):
        if pd.isna(published_at) or published_at < pd.Timestamp(since):
            continue
        if published_at > pd.Timestamp(current_time):
            continue
        article_count += 1

        if "source" in news.columns:
            source = news.iloc[index]["source"]
            if pd.notna(source) and str(source).strip():
                source_names = {str(source).strip()}
            else:
                source_names = set()
            if "duplicate_sources" in news.columns:
                source_names.update(_source_names(news.iloc[index]["duplicate_sources"]))
            for feed_name in source_names:
                per_feed[feed_name] = per_feed.get(feed_name, 0) + 1
        if "duplicate_sources" in news.columns and _source_names(
            news.iloc[index]["duplicate_sources"]
        ):
            duplicate_items += 1

        if "tickers" not in news.columns and "entities" not in news.columns:
            no_ticker_count += 1
            continue
        tickers = (
            _tag_tickers(news.iloc[index]["tickers"])
            if "tickers" in news.columns
            else _entity_tickers(news.iloc[index]["entities"])
        )
        if not tickers:
            no_ticker_count += 1
        for ticker in tickers:
            if ticker in per_ticker:
                per_ticker[ticker] += 1

    return NewsCoverageReport(
        since=since,
        per_ticker=per_ticker,
        per_feed=per_feed,
        no_ticker_count=no_ticker_count,
        no_ticker_share=no_ticker_count / article_count if article_count else 0.0,
        duplicate_items=duplicate_items,
        zero_feeds=[feed_name for feed_name, count in per_feed.items() if count == 0],
    )


def _entity_tickers(value: object) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        decoded = json.loads(value)
    elif isinstance(value, list):
        decoded = value
    elif pd.isna(value):
        return set()
    else:
        raise TypeError("Stored news entities must be a JSON array")

    if not isinstance(decoded, list):
        raise TypeError("Stored news entities must be a JSON array")
    entities = [NewsEntity.model_validate(entity) for entity in decoded]
    return {entity.symbol for entity in entities}


def _tag_tickers(value: object) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        decoded = json.loads(value)
    elif isinstance(value, list):
        decoded = value
    elif isinstance(value, tuple):
        decoded = list(value)
    elif callable(getattr(value, "tolist", None)):
        decoded = value.tolist()
    elif pd.isna(value):
        return set()
    else:
        raise TypeError("Stored news tickers must be a list of strings")
    if not isinstance(decoded, list) or not all(isinstance(ticker, str) for ticker in decoded):
        raise TypeError("Stored news tickers must be a list of strings")
    return set(decoded)


def _source_names(value: object) -> set[str]:
    if value is None:
        return set()
    if isinstance(value, str):
        decoded = json.loads(value)
    elif isinstance(value, list):
        decoded = value
    elif pd.isna(value):
        return set()
    else:
        raise TypeError("Stored duplicate sources must be a JSON array")
    if not isinstance(decoded, list) or not all(isinstance(source, str) for source in decoded):
        raise TypeError("Stored duplicate sources must be a JSON array of strings")
    return {source.strip() for source in decoded if source.strip()}


def normalize_company_name(name: str) -> str:
    """Normalize names only for conservative exact-match symbol resolution."""
    name = re.sub(r"^l['’]\s*", "", name.strip(), count=1, flags=re.IGNORECASE)
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().casefold()
    words = re.findall(r"[a-z0-9]+", ascii_name)
    legal_suffixes = (
        ("societe", "en", "commandite", "par", "actions"),
        ("societe", "anonyme"),
        ("societe", "europeenne"),
        ("societe", "par", "actions", "simplifiee"),
        ("limited", "liability", "company"),
        ("limited",),
        ("sasu",),
        ("s", "a", "s", "u"),
        ("s", "a", "s"),
        ("s", "e"),
        ("s", "a"),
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


def validate_financial_facts(
    raw_facts: pd.DataFrame,
    mapped_facts: pd.DataFrame,
    universe: Sequence[Stock],
) -> ValidationReport:
    """Validate XBRL provenance, issuer identity, units, duplicates, and core sanity."""
    required_columns = {
        "fact_id",
        "ticker",
        "isin",
        "value",
        "unit",
        "currency",
        "period_start",
        "period_end",
        "period_type",
        "metric",
        "concept_qname",
        "source_filing_id",
        "context_id",
        "source_locator",
        "source_sign",
        "scale",
        "dimensions",
        "duplicate_status",
    }
    issues: list[ValidationIssue] = []
    for label, frame in (("raw", raw_facts), ("mapped", mapped_facts)):
        missing_columns = required_columns - set(frame.columns)
        if missing_columns:
            issues.append(
                ValidationIssue(
                    code=f"missing_{label}_fact_columns",
                    message=(
                        f"Missing required {label} fact columns: "
                        f"{', '.join(sorted(missing_columns))}"
                    ),
                    severity="error",
                )
            )
    if any(issue.code.startswith("missing_") for issue in issues):
        return ValidationReport(issues=issues)

    stocks_by_ticker = {stock.ticker: stock for stock in universe}
    for label, frame in (("raw", raw_facts), ("mapped", mapped_facts)):
        duplicate_ids = frame["fact_id"].duplicated(keep=False)
        if duplicate_ids.any():
            issues.append(
                ValidationIssue(
                    code=f"duplicate_{label}_fact_identity",
                    message=f"Found {int(duplicate_ids.sum())} {label} facts with duplicate fact IDs",
                    severity="error",
                )
            )
        missing_locators = frame["source_locator"].isna() | frame["source_locator"].astype(
            str
        ).str.strip().eq("")
        if missing_locators.any():
            issues.append(
                ValidationIssue(
                    code=f"missing_{label}_fact_locator",
                    message=f"Found {int(missing_locators.sum())} {label} facts without a source locator",
                    severity="error",
                )
            )
        unknown_issuers = [
            row
            for row in frame.itertuples(index=False)
            if str(row.ticker) not in stocks_by_ticker
            or stocks_by_ticker[str(row.ticker)].isin != str(row.isin)
        ]
        if unknown_issuers:
            issues.append(
                ValidationIssue(
                    code=f"invalid_{label}_fact_issuer",
                    message=f"Found {len(unknown_issuers)} {label} facts with unknown ticker/ISIN mappings",
                    severity="error",
                )
            )
        conflicting = frame["duplicate_status"].astype(str).eq("conflicting")
        if conflicting.any():
            issues.append(
                ValidationIssue(
                    code=f"conflicting_{label}_duplicate_facts",
                    message=(
                        f"Found {int(conflicting.sum())} {label} facts in conflicting "
                        "duplicate groups; source rows were retained"
                    ),
                    severity="error",
                )
            )
        invalid_scales = frame["scale"].map(lambda value: not _valid_fact_scale(value))
        invalid_signs = frame["source_sign"].map(lambda value: not _valid_fact_sign(value))
        if invalid_scales.any() or invalid_signs.any():
            issues.append(
                ValidationIssue(
                    code=f"invalid_{label}_fact_scale_or_sign",
                    message=(
                        f"Found {int(invalid_scales.sum())} invalid scales and "
                        f"{int(invalid_signs.sum())} invalid source signs in {label} facts"
                    ),
                    severity="error",
                )
            )

    if not mapped_facts.empty:
        concept_identity = [
            "source_filing_id",
            "ticker",
            "metric",
            "period_start",
            "period_end",
            "period_type",
            "context_id",
            "unit",
        ]
        conflicting_concept_groups = [
            rows
            for _, rows in mapped_facts.groupby(concept_identity, dropna=False, sort=False)
            if rows["concept_qname"].nunique(dropna=False) > 1
            and rows["value"].nunique(dropna=False) > 1
        ]
        if conflicting_concept_groups:
            issues.append(
                ValidationIssue(
                    code="conflicting_metric_concept_values",
                    message=(
                        f"Found {len(conflicting_concept_groups)} ticker/metric/context "
                        "groups with different values across mapped concepts"
                    ),
                    severity="error",
                )
            )

        revenue = mapped_facts.loc[
            mapped_facts["metric"].astype(str).eq("revenue")
            & mapped_facts["dimensions"].map(lambda value: not has_dimensions(value))
        ]
        invalid_revenue = revenue["value"].map(
            lambda value: value is not None and not pd.isna(value) and Decimal(str(value)) <= 0
        )
        if invalid_revenue.any():
            issues.append(
                ValidationIssue(
                    code="nonpositive_revenue_fact",
                    message=f"Found {int(invalid_revenue.sum())} consolidated revenue facts not greater than zero",
                    severity="error",
                )
            )

        mixed_units = []
        for (ticker, metric), rows in mapped_facts.groupby(["ticker", "metric"], dropna=False):
            units = {str(unit) for unit in rows["unit"].dropna() if str(unit).strip()}
            if len(units) > 1:
                mixed_units.append(f"{ticker}/{metric}")
        if mixed_units:
            issues.append(
                ValidationIssue(
                    code="mixed_fact_units",
                    message=f"Found metrics with multiple units: {', '.join(sorted(mixed_units))}",
                    severity="warning",
                )
            )

        issues.extend(_equity_asset_issues(mapped_facts))

    return ValidationReport(issues=issues)


def financial_fact_coverage(
    mapped_facts: pd.DataFrame,
    universe: Sequence[Stock],
    metric_keys: Sequence[str],
) -> dict[str, dict[str, int]]:
    """Count consolidated mapped facts for every ticker and configured metric."""
    coverage = {stock.ticker: dict.fromkeys(metric_keys, 0) for stock in universe}
    if mapped_facts.empty or not {"ticker", "metric", "dimensions"} <= set(mapped_facts.columns):
        return coverage
    consolidated = mapped_facts.loc[
        mapped_facts["dimensions"].map(lambda value: not has_dimensions(value))
    ]
    counts = consolidated.groupby(["ticker", "metric"]).size()
    for (ticker, metric), count in counts.items():
        if ticker in coverage and metric in coverage[ticker]:
            coverage[ticker][metric] = int(count)
    return coverage


def _valid_fact_scale(value: object) -> bool:
    if value is None or pd.isna(value):
        return True
    try:
        scale = Decimal(str(value))
    except InvalidOperation:
        return False
    return scale == scale.to_integral_value()


def _valid_fact_sign(value: object) -> bool:
    return value is None or pd.isna(value) or str(value) in {"-", "+"}


def _equity_asset_issues(mapped_facts: pd.DataFrame) -> list[ValidationIssue]:
    consolidated = mapped_facts.loc[
        mapped_facts["dimensions"].map(lambda value: not has_dimensions(value))
    ]
    keyed_values: dict[tuple[str, str, str, str], dict[str, list[Decimal]]] = {}
    for row in consolidated.itertuples(index=False):
        if row.metric not in {"equity", "assets"} or row.value is None or pd.isna(row.value):
            continue
        key = (str(row.ticker), str(row.period_end), str(row.currency), str(row.period_type))
        keyed_values.setdefault(key, {}).setdefault(str(row.metric), []).append(
            Decimal(str(row.value))
        )
    inconsistent = [
        key
        for key, values in keyed_values.items()
        if values.get("equity")
        and values.get("assets")
        and any(equity > assets for equity in values["equity"] for assets in values["assets"])
    ]
    if not inconsistent:
        return []
    return [
        ValidationIssue(
            code="equity_exceeds_assets",
            message=f"Found equity greater than assets for {len(inconsistent)} ticker/period combinations",
            severity="error",
        )
    ]
