"""Grounded evidence gathering for questions and daily market briefs."""

import math
import re
from datetime import date as Date
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from finagent.api.service import RetrievalService
from finagent.filings.info_financiere import quarterly_reporting_period
from finagent.market.factor_storage import read_factor_prices
from finagent.market.factors import factor_history_start, load_factors
from finagent.moves import UNUSUAL_Z_THRESHOLD, brief_focus_tickers, compute_daily_moves
from finagent.news.coverage import NewsCoverage
from finagent.news.storage import parse_news_tags
from finagent.news.tagging import EntityTagger
from finagent.retrieval.query import (
    build_multi_queries,
    expand_metric_query,
    normalize_reporting_period,
    parse_reporting_period,
)
from finagent.retrieval.search import bm25_search, parse_as_of, prefilter_chunks
from finagent.storage import read_prices


def _optional_text(value: object) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text if text and text.lower() not in {"nan", "none", "null"} else None


class Evidence(BaseModel):
    id: str
    kind: Literal["price", "factor", "news", "filing"]
    ticker: str
    company_name: str | None = None
    title: str = Field(max_length=300)
    text: str = Field(max_length=1200)
    truncated: bool = False
    published_at: str | None = None
    source_link: str | None = None
    date_estimated: bool | None = None
    related_tickers: list[str] = Field(default_factory=list)
    source_name: str | None = None
    publisher: str | None = None
    metadata_only: bool = False


class AssistantTicker(BaseModel):
    ticker: str
    company_name: str


class AssistantDataStatus(BaseModel):
    latest_price_date: Date | None


class AssistantRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    ticker: str = Field(min_length=1, max_length=30)
    question: str = Field(min_length=1, max_length=1000)
    as_of: Date = Field(ge=Date(1970, 1, 1), le=Date(2099, 12, 31))
    generate: bool = False
    language: Literal["en", "fr"] = "en"


class BriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: Date = Field(ge=Date(1970, 1, 1), le=Date(2099, 12, 31))
    generate: Literal[True]
    language: Literal["en", "fr"] = "en"


class Statement(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=1000)
    source_ids: list[str] = Field(min_length=1, max_length=10)


class GeneratedAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    insufficient_evidence: bool
    statements: list[Statement] = Field(max_length=12)


class TokenUsage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class ProviderExchange(BaseModel):
    request_body: str
    response_body: str


class BriefMover(BaseModel):
    ticker: str
    company_name: str
    change_percent: float
    close: float
    z_score: float | None = None
    is_focus: bool
    price_evidence_id: str
    related_evidence_ids: list[str]


class BriefFactor(BaseModel):
    factor: str
    symbol: str
    description: str
    unit: str
    close: float | None = None
    as_of: Date | None = None
    change: float | None = None
    change_unit: Literal["percent", "basis_points"]
    z_score: float | None = None
    evidence_id: str | None = None


class BriefPoint(BaseModel):
    date: Date
    close: float


class CompanyPriceHistory(BaseModel):
    ticker: str
    company_name: str
    start: Date
    end: Date
    history: list[BriefPoint]
    change: float | None = None
    z_score: float | None = None
    warnings: list[str] = Field(default_factory=list)


class BriefReport(BaseModel):
    movers: list[BriefMover]
    market_news_ids: list[str]
    factors: list[BriefFactor] = Field(default_factory=list)
    cac40_history_start: Date | None = None
    cac40_history: list[BriefPoint] = Field(default_factory=list)


class AssistantResponse(BaseModel):
    status: Literal["evidence_only", "generated", "insufficient_evidence"]
    statements: list[Statement] = Field(default_factory=list)
    news_statements: list[Statement] = Field(default_factory=list)
    news_unsummarized_ids: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model: str | None = None
    usage: TokenUsage | None = None
    provider_exchange: ProviderExchange | None = None
    news_provider_exchanges: list[ProviderExchange] = Field(default_factory=list)
    requested_date: Date | None = None
    effective_date: Date | None = None
    news_coverage: NewsCoverage | None = None
    brief: BriefReport | None = None


def _price_rows(root: Path) -> pd.DataFrame | None:
    path = root / "data" / "parquet" / "prices.parquet"
    if not path.is_file():
        return None
    return read_prices(path)


def latest_price_date(root: Path, as_of: Date) -> Date | None:
    """Return the latest stored price date not later than the requested day."""
    prices = _price_rows(root)
    if prices is None or prices.empty:
        return None
    dates = pd.to_datetime(prices["date"], errors="raise").dt.date
    dates = dates.loc[dates.le(as_of)]
    return dates.max() if not dates.empty else None


def company_price_history(
    retrieval: RetrievalService, ticker: str, as_of: Date, warnings: list[str]
) -> CompanyPriceHistory:
    """Return one calendar year of stored company closes without future prices."""
    ticker = ticker.upper()
    if ticker not in retrieval.stocks:
        raise ValueError(f"Unknown universe ticker: {ticker}")
    start = max(Date(1970, 1, 1), factor_history_start(as_of))
    result = CompanyPriceHistory(
        ticker=ticker,
        company_name=retrieval.stocks[ticker].name,
        start=start,
        end=as_of,
        history=[],
        warnings=warnings,
    )
    prices = _price_rows(retrieval.root)
    if prices is None or prices.empty:
        return result
    rows = prices.loc[prices["ticker"].astype(str).eq(ticker)].copy()
    rows["date"] = pd.to_datetime(rows["date"], errors="raise").dt.date
    rows["close"] = pd.to_numeric(rows["close"], errors="raise")
    rows = rows.loc[rows["date"].le(as_of)].sort_values("date")
    if rows["date"].duplicated().any():
        raise ValueError(f"Duplicate stored prices for {ticker}")
    if (
        rows["close"].isna().any()
        or not rows["close"].map(lambda close: math.isfinite(close) and close >= 0).all()
    ):
        raise ValueError(f"Invalid stored closing price for {ticker}")
    history = rows.loc[rows["date"].ge(start)]
    result.history = [
        BriefPoint(date=row.date, close=float(row.close)) for row in history.itertuples(index=False)
    ]
    if not history.empty:
        moves = compute_daily_moves(rows, pd.DataFrame(), [], history.iloc[-1]["date"])
        if moves:
            result.change = moves[0].change
            result.z_score = moves[0].z_score
    return result


def _price_evidence(prices: pd.DataFrame, ticker: str, as_of: Date) -> Evidence | None:
    required = {"ticker", "date", "close"}
    if not required.issubset(prices.columns):
        raise ValueError("Stored prices are missing ticker, date or close")
    rows = prices.loc[prices["ticker"].astype(str).eq(ticker), ["date", "close"]].copy()
    rows["date"] = pd.to_datetime(rows["date"], errors="raise").dt.date
    rows["close"] = pd.to_numeric(rows["close"], errors="raise")
    rows = rows.loc[rows["date"].le(as_of)].sort_values("date")
    if rows["date"].duplicated().any():
        raise ValueError(f"Duplicate stored prices for {ticker}")
    rows = rows.dropna(subset=["close"])
    if rows.empty:
        return None
    current = rows.iloc[-1]
    close = float(current["close"])
    if not math.isfinite(close) or close < 0:
        raise ValueError(f"Invalid stored closing price for {ticker}")
    text = f"Closing price for {ticker} on {current['date']}: {close:.4f} EUR."
    if len(rows) > 1:
        previous = rows.iloc[-2]
        previous_close = float(previous["close"])
        if not math.isfinite(previous_close) or previous_close < 0:
            raise ValueError(f"Invalid stored previous closing price for {ticker}")
        text += f" Previous observed close on {previous['date']}: {previous_close:.4f} EUR."
        if previous_close:
            text += f" Close-to-close change: {(close / previous_close - 1) * 100:.2f}%."
    return Evidence(
        id="",
        kind="price",
        ticker=ticker,
        title="Yahoo Finance daily price",
        text=text,
        published_at=str(current["date"]),
    )


def _safe_source_link(link: str) -> str | None:
    if link.startswith("/chunks/"):
        return link
    parsed = urlsplit(link)
    if (
        parsed.scheme in {"http", "https"}
        and parsed.hostname
        and parsed.username is None
        and parsed.password is None
    ):
        return link
    return None


def _document_evidence(
    retrieval: RetrievalService,
    ticker: str,
    as_of: Date,
    *,
    query: str | None,
    since: Date | None = None,
    per_kind: int = 3,
    kinds: tuple[Literal["news", "filing"], ...] = ("news", "filing"),
    filing_quarter: tuple[int, int] | None = None,
    reporting_period: str | None = None,
) -> list[Evidence]:
    if retrieval.chunks.empty:
        return []
    selected = prefilter_chunks(retrieval.chunks, as_of=as_of)
    source_ids: set[str] = set()
    if not retrieval.sources.empty:
        published = pd.to_datetime(retrieval.sources["published_at"], utc=True, errors="coerce")
        source_ids = set(
            retrieval.sources.loc[
                retrieval.sources["ticker"].astype(str).eq(ticker)
                & published.le(pd.Timestamp(parse_as_of(as_of))),
                "chunk_id",
            ].astype(str)
        )
    selected = selected.loc[
        selected["ticker"].astype(str).eq(ticker)
        | selected["chunk_id"].astype(str).isin(source_ids)
    ]
    if since is not None:
        published = pd.to_datetime(selected["published_at"], utc=True, errors="coerce")
        # A previous Paris calendar day ends immediately before this one begins.
        selected = selected.loc[published.gt(pd.Timestamp(parse_as_of(since - timedelta(days=1))))]
    results: list[Evidence] = []
    for kind in kinds:
        subset = selected.loc[selected["source_type"].astype(str).eq(kind)]
        if kind == "filing" and reporting_period is not None:
            filing_periods = subset["reporting_period"].astype("string")
            normalized_periods = filing_periods.map(normalize_reporting_period)
            has_period = filing_periods.notna()
            subset = subset.loc[~has_period | normalized_periods.eq(reporting_period)]
        matching_sources = pd.DataFrame()
        filing_titles: dict[str, str] = {}
        if kind == "filing" and filing_quarter is not None:
            if not retrieval.filings.empty:
                filing_titles = {
                    str(row.filing_id): str(row.title)
                    for row in retrieval.filings.itertuples(index=False)
                    if getattr(row, "ticker", None) == ticker
                    and quarterly_reporting_period(str(row.title)) == filing_quarter
                }
            matching_sources = (
                retrieval.sources.loc[
                    retrieval.sources["ticker"].astype(str).eq(ticker)
                    & retrieval.sources["source_record_id"].astype(str).isin(filing_titles)
                    & pd.to_datetime(
                        retrieval.sources["published_at"], utc=True, errors="coerce"
                    ).le(pd.Timestamp(parse_as_of(as_of)))
                ]
                if not retrieval.sources.empty
                else pd.DataFrame()
            )
            matching_ids = (
                set(matching_sources["chunk_id"].astype(str))
                if not matching_sources.empty
                else set()
            )
            if since is not None and not matching_sources.empty:
                published = pd.to_datetime(
                    matching_sources["published_at"], utc=True, errors="coerce"
                )
                matching_sources = matching_sources.loc[
                    published.gt(pd.Timestamp(parse_as_of(since - timedelta(days=1))))
                ]
                matching_ids = set(matching_sources["chunk_id"].astype(str))
            subset = retrieval.chunks.loc[
                retrieval.chunks["source_type"].astype(str).eq("filing")
                & retrieval.chunks["chunk_id"].astype(str).isin(matching_ids)
            ]
        estimated_dates: dict[str, bool] = {}
        news_path = retrieval.root / "data" / "parquet" / "news.parquet"
        news_sources: dict[str, tuple[str | None, str | None]] = {}
        if kind == "news" and not subset.empty and news_path.is_file():
            metadata = pd.read_parquet(
                news_path,
                columns=["uuid", "date_estimated", "source", "publisher"],
            )
            estimated_dates = dict(
                zip(
                    metadata["uuid"].astype(str),
                    metadata["date_estimated"].astype(bool),
                    strict=True,
                )
            )
            news_sources = {
                str(row.uuid): (
                    _optional_text(getattr(row, "source", None)),
                    _optional_text(getattr(row, "publisher", None)),
                )
                for row in metadata.itertuples(index=False)
            }
        if query:
            queries = build_multi_queries(
                query,
                ticker=ticker,
                company_name=retrieval.stocks[ticker].name,
                reporting_period=reporting_period,
            )
            ranked, _mode, _ = retrieval.multi_query_search(
                queries=queries,
                ticker=ticker,
                as_of=as_of,
                limit=per_kind * 3,
            )
            allowed_chunk_ids = set(subset["chunk_id"].astype(str))
            ids = [
                str(item["chunk_id"])
                for item in ranked
                if str(item["chunk_id"]) in allowed_chunk_ids
            ]
            if not ids:
                fallback = bm25_search(subset, expand_metric_query(query), limit=per_kind * 3)
                ids = [str(item["chunk_id"]) for item in fallback]
        else:
            ids = (
                subset.sort_values("published_at", ascending=False)["chunk_id"].astype(str).tolist()
            )
        seen: set[str] = set()
        for chunk_id in ids:
            detail = retrieval.chunk_detail(chunk_id)
            if detail is None:
                raise ValueError(f"Indexed passage is missing: {chunk_id}")
            if detail.text in seen:
                continue
            seen.add(detail.text)
            title = detail.title or detail.doc_type
            published_at = detail.published_at.isoformat() if detail.published_at else None
            source_link = _safe_source_link(detail.source_link)
            if kind == "filing" and filing_quarter is not None:
                source = matching_sources.loc[
                    matching_sources["chunk_id"].astype(str).eq(chunk_id)
                ].iloc[0]
                title = filing_titles[str(source["source_record_id"])]
                published_at = pd.Timestamp(source["published_at"]).isoformat()
                source_url = str(source["source_url"])
                source_link = _safe_source_link(source_url)
                page = re.search(r"#p(\d+)(?:#|$)", str(source["source_locator"]))
                if source_link and page and urlsplit(source_link).path.lower().endswith(".pdf"):
                    source_link += f"#page={page.group(1)}"
                elif not source_link and source_url == detail.source_url:
                    source_link = _safe_source_link(detail.source_link)
            if kind == "news" and detail.text.strip():
                title = detail.text.splitlines()[0]
            date_estimated = None
            source_name = None
            publisher = None
            if kind == "news" and detail.section and detail.section.startswith("news:"):
                news_id = detail.section.removeprefix("news:").rsplit(":", 1)[0]
                date_estimated = estimated_dates.get(news_id)
                source_name, publisher = news_sources.get(news_id, (None, None))
            results.append(
                Evidence(
                    id="",
                    kind=kind,
                    ticker=ticker,
                    title=title[:300],
                    text=detail.text[:1200],
                    truncated=len(detail.text) > 1200,
                    published_at=published_at,
                    source_link=source_link,
                    date_estimated=date_estimated,
                    source_name=source_name,
                    publisher=publisher,
                    metadata_only=kind == "news",
                )
            )
            if len(seen) == per_kind:
                break
    return results


def _number_evidence(items: list[Evidence]) -> list[Evidence]:
    return [item.model_copy(update={"id": f"S{index}"}) for index, item in enumerate(items, 1)]


_MARKET_THEMES = {
    "oil_energy",
    "rates_central_banks",
    "fx",
    "inflation",
    "geopolitics",
    "equities_general",
    "commodities_other",
}
_MARKET_TERMS = re.compile(
    r"(?<!\w)(?:euro(?:zone)?|bunds?|oat|obligations?\s+(?:fran[cç]aises?|allemandes?)|"
    r"european\s+(?:bonds?|yields?))(?!\w)",
    re.IGNORECASE,
)


def _brief_news(
    retrieval: RetrievalService, target_date: Date, focus_tickers: list[str]
) -> list[Evidence]:
    path = retrieval.root / "data" / "parquet" / "news.parquet"
    if not path.is_file():
        return []
    news = pd.read_parquet(
        path,
        columns=[
            "uuid",
            "title",
            "description",
            "url",
            "published_at",
            "date_estimated",
            "tickers",
            "source",
            "publisher",
        ],
    )
    if news.empty:
        return []
    published = pd.to_datetime(news["published_at"], utc=True, errors="raise")
    cutoff = pd.Timestamp(parse_as_of(target_date))
    start = pd.Timestamp(parse_as_of(target_date - timedelta(days=7)))
    selected = news.loc[published.gt(start) & published.le(cutoff)].sort_values(
        ["published_at", "uuid"], ascending=[False, True], kind="mergesort"
    )
    day_start = pd.Timestamp(parse_as_of(target_date - timedelta(days=1)))
    focus = set(focus_tickers)
    tagger = EntityTagger(list(retrieval.stocks.values()))
    priority = {ticker: index for index, ticker in enumerate(focus_tickers)}
    ranked: list[tuple[int, Evidence]] = []
    for row in selected.itertuples(index=False):
        title = str(row.title).strip()
        description = row.description if isinstance(row.description, str) else ""
        tags = tagger.tag(title, description)
        tickers = set(tags.tickers) | (set(parse_news_tags(row.tickers)) & retrieval.stocks.keys())
        focused = focus.intersection(tickers)
        is_today = pd.Timestamp(row.published_at) > day_start
        is_market = bool(set(tags.themes) & _MARKET_THEMES) or bool(
            _MARKET_TERMS.search(f"{title} {description}")
        )
        if not (focused or (is_today and (tickers or is_market))):
            continue
        text = description.strip() or title
        related = sorted(tickers, key=lambda ticker: (priority.get(ticker, len(priority)), ticker))
        ranked.append(
            (
                min((priority[ticker] for ticker in focused), default=len(priority)),
                Evidence(
                    id="",
                    kind="news",
                    ticker=related[0] if related else "",
                    company_name=retrieval.stocks[related[0]].name if related else None,
                    title=title[:300],
                    text=text[:1200],
                    truncated=len(text) > 1200,
                    published_at=row.published_at.isoformat(),
                    source_link=_safe_source_link(str(row.url)),
                    date_estimated=bool(row.date_estimated),
                    related_tickers=related,
                    source_name=_optional_text(getattr(row, "source", None)),
                    publisher=_optional_text(getattr(row, "publisher", None)),
                    metadata_only=True,
                ),
            )
        )
    ranked.sort(key=lambda item: item[0])
    return [item for _, item in ranked]


def question_evidence(
    retrieval: RetrievalService, request: AssistantRequest
) -> tuple[list[Evidence], list[str]]:
    """Gather bounded local evidence without calling a model or network."""
    ticker = request.ticker.upper()
    if ticker not in retrieval.stocks:
        raise ValueError(f"Unknown universe ticker: {ticker}")
    warnings: list[str] = []
    evidence: list[Evidence] = []
    quarter = quarterly_reporting_period(request.question)
    reporting_period = parse_reporting_period(request.question)
    prices = _price_rows(retrieval.root)
    price = _price_evidence(prices, ticker, request.as_of) if prices is not None else None
    if price is None:
        warnings.append("No stored price is available for this company as of the selected date.")
    else:
        evidence.append(price.model_copy(update={"company_name": retrieval.stocks[ticker].name}))
        if price.published_at != str(request.as_of):
            warnings.append(
                f"Latest stored price is from {price.published_at}, not {request.as_of}."
            )
    documents = _document_evidence(
        retrieval,
        ticker,
        request.as_of,
        query=request.question,
        filing_quarter=quarter,
        reporting_period=reporting_period,
    )
    if retrieval.last_multi_query_diagnostics:
        warnings.extend(retrieval.last_multi_query_diagnostics)
    for kind in ("news", "filing"):
        if not any(item.kind == kind for item in documents):
            warnings.append(f"No indexed {kind} passage matched the question.")
    evidence.extend(
        item.model_copy(update={"company_name": retrieval.stocks[ticker].name})
        for item in documents
    )
    warnings.append(
        "Publication-date filtering does not guarantee that the reporting period matches the question."
    )
    return _number_evidence(evidence), warnings


def question_filing_refresh_window(
    request: AssistantRequest, evidence: list[Evidence]
) -> tuple[Date, Date, tuple[int, int] | None] | None:
    """Return the company filing archive window for a question."""
    del evidence
    since = Date(2023, 1, 1)
    target = request.as_of
    quarter = quarterly_reporting_period(request.question)
    return (since, target, quarter) if since <= target else None


def _factor_context(
    root: Path, target_date: Date
) -> tuple[list[BriefFactor], list[BriefPoint], list[Evidence], list[str]]:
    factors = load_factors()
    path = root / "data" / "parquet" / "factor_prices.parquet"
    prices = read_factor_prices(path) if path.is_file() else pd.DataFrame()
    if not prices.empty:
        prices = prices.copy()
        prices["date"] = pd.to_datetime(prices["date"], errors="raise").dt.date
        prices = prices.loc[prices["date"].le(target_date)]
    indicators: list[BriefFactor] = []
    history: list[BriefPoint] = []
    evidence: list[Evidence] = []
    warnings: list[str] = []
    if not prices.empty:
        warnings.append(
            "Indicator daily closes can reflect different market time zones and closing times."
        )
    current_day = target_date == datetime.now(ZoneInfo("Europe/Paris")).date()
    if current_day:
        warnings.append(
            "Same-day VIX, EUR/USD and Brent bars are excluded until the next Paris day "
            "because their market sessions may still be open."
        )
    for factor in factors:
        indicator = BriefFactor(
            factor=factor.factor,
            symbol=factor.symbol,
            description=factor.description,
            unit=factor.unit,
            change_unit="percent" if factor.move_measure == "percentage_return" else "basis_points",
        )
        rows = (
            prices.loc[prices["factor"].eq(factor.factor)].sort_values("date")
            if not prices.empty
            else prices
        )
        if current_day and factor.factor != "cac40" and not rows.empty:
            rows = rows.loc[rows["date"].lt(target_date)]
        if rows.empty:
            warnings.append(
                f"No {factor.description} data is available on or before {target_date}."
            )
            indicators.append(indicator)
            continue
        closes = pd.to_numeric(rows["close"], errors="raise")
        if not closes.map(math.isfinite).all():
            raise ValueError(f"Invalid stored closing price for factor {factor.factor}")
        as_of = rows.iloc[-1]["date"]
        close = float(closes.iloc[-1])
        moves = compute_daily_moves(pd.DataFrame(), rows, [factor], as_of)
        move = moves[0] if moves else None
        indicator.close = close
        indicator.as_of = as_of
        if move is not None:
            indicator.change = move.change
            indicator.z_score = move.z_score
        if as_of != target_date:
            warnings.append(
                f"{factor.description} latest available close is from {as_of}, not {target_date}."
            )
        if factor.factor == "cac40":
            start = factor_history_start(target_date)
            window = rows.loc[rows["date"].ge(start)]
            history = [
                BriefPoint(date=row.date, close=float(row.close))
                for row in window.itertuples(index=False)
            ]
            if rows["date"].min() > start + timedelta(days=7):
                warnings.append("CAC 40 chart history does not cover the full rolling year.")
            if indicator.z_score is None:
                warnings.append(
                    "CAC 40 z-score is unavailable (insufficient history or zero volatility)."
                )
        text = (
            f"{factor.description} ({factor.symbol}) close on {as_of}: {close:.6f} {factor.unit}."
        )
        if move is not None:
            text += f" Close-to-close change: {move.change:+.6f} {move.change_unit}."
            text += (
                f" 60-return z-score: {move.z_score:.6f}."
                if move.z_score is not None
                else " 60-return z-score is unavailable."
            )
        else:
            text += " Close-to-close change is unavailable."
        evidence.append(
            Evidence(
                id="",
                kind="factor",
                ticker=factor.symbol,
                title=f"{factor.description} (Yahoo Finance)",
                text=text,
                published_at=str(as_of),
            )
        )
        indicators.append(indicator)
    return indicators, history, evidence, warnings


def brief_evidence(
    retrieval: RetrievalService, target_date: Date
) -> tuple[list[Evidence], list[str]]:
    """Gather all stock moves and documents for large or unusual moves."""
    prices = _price_rows(retrieval.root)
    if prices is None:
        return [], ["No stored price history is available; ingest prices first."]
    moves = [
        move
        for move in compute_daily_moves(prices, pd.DataFrame(), [], target_date)
        if move.asset in retrieval.stocks
    ]
    moves.sort(key=lambda move: (-abs(move.change), move.asset))
    if not moves:
        return [], [f"No comparable stock closes are available for {target_date}."]
    evidence: list[Evidence] = []
    focus_tickers = brief_focus_tickers(moves)
    focus = set(focus_tickers)
    for move in moves:
        price = _price_evidence(prices, move.asset, target_date)
        if price is None:
            raise ValueError(f"Price evidence unexpectedly missing for {move.asset}")
        name = retrieval.stocks[move.asset].name
        text = price.text
        if move.z_score is None:
            text += " The 60-return z-score is unavailable."
        else:
            text += (
                f" 60-return z-score: {move.z_score:.6f}. "
                f"Absolute z-score exceeds {UNUSUAL_Z_THRESHOLD:g}: "
                f"{'yes' if abs(move.z_score) > UNUSUAL_Z_THRESHOLD else 'no'}."
            )
        evidence.append(price.model_copy(update={"company_name": name, "text": text}))
        if move.asset not in focus:
            continue
        documents = _document_evidence(
            retrieval,
            move.asset,
            target_date,
            query=None,
            since=target_date - timedelta(days=6),
            per_kind=1,
            kinds=("filing",),
        )
        for item in documents:
            evidence.append(item.model_copy(update={"company_name": name}))
    market_news = _brief_news(retrieval, target_date, focus_tickers)
    evidence.extend(market_news)
    _, _, factor_evidence, factor_warnings = _factor_context(retrieval.root, target_date)
    evidence.extend(factor_evidence)
    warnings = [
        "Charts include all companies with two comparable closes; coverage may be incomplete.",
        "Recent news or filings may be missing for individual companies.",
        "Related news and filings do not establish the cause of a price move.",
        "News includes matching CAC 40 and market-wide stories from the report day, plus matching news for the five largest moves and all stocks with |z| > 2 from the preceding six days.",
        "News relevance uses automatic rules and may miss or misclassify stories; source coverage may be incomplete.",
        "Related filings cover the five largest moves and all stocks with |z| > 2, using indexed items from the selected Paris day and six preceding days.",
    ]
    warnings.extend(factor_warnings)
    day_start = pd.Timestamp(parse_as_of(target_date - timedelta(days=1)))
    if not any(
        item.published_at is not None and pd.Timestamp(item.published_at) > day_start
        for item in market_news
    ):
        warnings.append(
            "No relevant report-day news was found in the local archive or available RSS entries; "
            "RSS feeds may not retain historical articles."
        )
    for kind in ("news", "filing"):
        if not any(item.kind == kind and item.ticker for item in evidence):
            warnings.append(f"No recent {kind} items are available for these companies.")
    return _number_evidence(evidence), warnings


def brief_report(
    retrieval: RetrievalService, target_date: Date, evidence: list[Evidence]
) -> BriefReport:
    """Build chart data and citation links from the same evidence as the brief."""
    prices = _price_rows(retrieval.root)
    if prices is None:
        return BriefReport(movers=[], market_news_ids=[])
    moves = [
        move
        for move in compute_daily_moves(prices, pd.DataFrame(), [], target_date)
        if move.asset in retrieval.stocks
    ]
    moves.sort(key=lambda move: (-abs(move.change), move.asset))
    focus = set(brief_focus_tickers(moves))
    movers: list[BriefMover] = []
    for move in moves:
        price = next(
            item for item in evidence if item.kind == "price" and item.ticker == move.asset
        )
        movers.append(
            BriefMover(
                ticker=move.asset,
                company_name=retrieval.stocks[move.asset].name,
                change_percent=move.change,
                close=move.close,
                z_score=move.z_score,
                is_focus=move.asset in focus,
                price_evidence_id=price.id,
                related_evidence_ids=[
                    item.id
                    for item in evidence
                    if item.kind in {"news", "filing"}
                    and (item.ticker == move.asset or move.asset in item.related_tickers)
                ],
            )
        )
    factors, history, _, _ = _factor_context(retrieval.root, target_date)
    for factor in factors:
        source = next(
            (item for item in evidence if item.kind == "factor" and item.ticker == factor.symbol),
            None,
        )
        factor.evidence_id = source.id if source else None
    return BriefReport(
        movers=movers,
        market_news_ids=[
            item.id
            for item in evidence
            if item.kind == "news"
            and item.published_at is not None
            and pd.Timestamp(parse_as_of(target_date - timedelta(days=1)))
            < pd.Timestamp(item.published_at)
            <= pd.Timestamp(parse_as_of(target_date))
        ],
        factors=factors,
        cac40_history_start=factor_history_start(target_date),
        cac40_history=history,
    )
