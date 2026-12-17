"""Refresh a bounded set of public documents for a daily brief."""

import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pandas as pd
import pymupdf

from finagent.api.service import RetrievalService
from finagent.filings.archive import read_filing_archive, record_filing_archive
from finagent.filings.info_financiere import InfoFinanciereProvider, quarterly_reporting_period
from finagent.filings.models import Filing
from finagent.filings.pdf import chunk_filing_pages, extract_pdf_pages
from finagent.filings.storage import upsert_filing_chunks, upsert_filings
from finagent.news.base import NewsQuery
from finagent.news.coverage import read_news_coverage, record_news_coverage
from finagent.news.rss import RssProvider
from finagent.news.storage import (
    read_news,
    upsert_news,
)
from finagent.news.tagging import EntityTagger, enrich_news_item
from finagent.retrieval.ingestion import build_full_corpus
from finagent.retrieval.storage import upsert_chunk_sources, upsert_retrieval_chunks
from finagent.universe import Stock

logger = logging.getLogger(__name__)
PARIS = ZoneInfo("Europe/Paris")
MAX_ATTACHMENTS = 5
MAX_PDF_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 150


class BriefSourceRefresher:
    """Fetch metadata and selected filings, incrementally indexing selected sources."""

    def refresh(
        self, retrieval: RetrievalService, tickers: list[str], target: date
    ) -> tuple[RetrievalService, list[str]]:
        stocks = [retrieval.stocks[ticker] for ticker in tickers]
        since = target - timedelta(days=6)
        warnings: list[str] = [
            "RSS feeds may not retain historical news; coverage is not exhaustive.",
            "AMF refresh covers verified issuers, supported filing types and at most five new attachments (PDF extraction only).",
        ]
        coverage_path = retrieval.root / "data" / "state" / "news-coverage.sqlite3"
        coverage = read_news_coverage(coverage_path, target)
        if coverage.status == "full":
            news_ids = self._stored_news_ids(retrieval.root, since, target)
            successful_sources = coverage.successful_sources
            failed_sources = coverage.failed_sources
        else:
            news_ids, successful_sources, failed_sources = self._news(
                retrieval.root,
                list(retrieval.stocks.values()),
                tickers,
                since,
                target,
                warnings,
            )
            today = datetime.now(PARIS).date()
            coverage_status = "partial"
            if target < today and successful_sources:
                coverage_status = "full"
            record_news_coverage(
                coverage_path,
                target,
                coverage_status if successful_sources else "none",
                ingested_at=datetime.now(UTC),
                successful_sources=successful_sources,
                failed_sources=failed_sources,
                detail="Live refresh can be incomplete during the day or when a configured feed fails.",
            )
        filing_ids = self._filings(retrieval.root, stocks, since, target, warnings)
        return self._index_sources(retrieval, news_ids, filing_ids), warnings

    def refresh_question_filings(
        self,
        retrieval: RetrievalService,
        ticker: str,
        since: date,
        target: date,
        *,
        quarter: tuple[int, int] | None,
        max_attachments: int = 100,
    ) -> tuple[RetrievalService, list[str]]:
        """Refresh and index the company filing archive for one question."""
        warnings: list[str] = []
        filing_ids = self._filings(
            retrieval.root,
            [retrieval.stocks[ticker]],
            since,
            target,
            warnings,
            quarter=quarter,
            max_attachments=max_attachments,
        )
        state_path = retrieval.root / "data" / "state" / "filings-archive.sqlite3"
        status = (
            "complete"
            if not filing_ids
            and not any(
                "Deferred" in warning or "not extracted" in warning or "refresh failed" in warning
                for warning in warnings
            )
            else "partial"
        )
        _, _, _, previous_pending = read_filing_archive(state_path, ticker)
        record_filing_archive(
            state_path,
            ticker,
            status=status,
            earliest_date=since,
            latest_checked_at=datetime.now(UTC),
            pending_count=max(previous_pending, len(filing_ids)),
        )
        return self._index_sources(retrieval, set(), filing_ids), warnings

    def _index_sources(
        self, retrieval: RetrievalService, news_ids: set[str], filing_ids: set[str]
    ) -> RetrievalService:
        indexed = (
            set(retrieval.sources["source_record_id"].dropna().astype(str))
            if not retrieval.sources.empty
            else set()
        )
        filing_ids -= indexed
        if not news_ids and not filing_ids:
            return retrieval
        chunks, sources = build_full_corpus(
            retrieval.root, news_ids=news_ids, filing_ids=filing_ids, include_staged=False
        )
        existing_chunks = (
            set(retrieval.chunks["chunk_id"].astype(str)) if not retrieval.chunks.empty else set()
        )
        upsert_retrieval_chunks(
            [chunk for chunk in chunks if chunk.chunk_id not in existing_chunks],
            retrieval.chunks_path,
        )
        upsert_chunk_sources(sources, retrieval.sources_path)
        return RetrievalService(root=retrieval.root, embeddings=retrieval.embeddings)

    def _stored_news_ids(self, root: Path, since: date, target: date) -> set[str]:
        path = root / "data" / "parquet" / "news.parquet"
        if not path.is_file():
            return set()
        stored = read_news(path)
        if stored.empty:
            return set()
        dates = pd.to_datetime(stored["published_at"], utc=True).dt.tz_convert(PARIS).dt.date
        return set(stored.loc[dates.between(since, target), "uuid"].astype(str))

    def _news(
        self,
        root: Path,
        stocks: list[Stock],
        tickers: list[str],
        since: date,
        target: date,
        warnings: list[str],
    ) -> tuple[set[str], list[str], list[str]]:
        try:
            with RssProvider(
                feeds_path=root / "config" / "feeds.yaml",
                state_path=root / "data" / "state" / "rss-state.sqlite3",
                stocks=stocks,
                max_google_companies=max(1, len(tickers)),
            ) as provider:
                result = provider.fetch_news(
                    NewsQuery(published_after=since, symbols=tickers, limit=100),
                    force=True,
                    until=target,
                    all_items=True,
                )
                stats = getattr(provider, "last_run_stats", [])
            successful_sources = [
                stat.feed_name
                for stat in stats
                if stat.outcome in {"ok", "empty_feed", "no_new_entries", "not_modified"}
            ]
            failed_sources = [
                stat.feed_name
                for stat in stats
                if stat.outcome not in {"ok", "empty_feed", "no_new_entries", "not_modified"}
            ]
            warnings.extend(f"RSS feed skipped: {reason}" for reason in result.skipped_feeds)
            if not result.items:
                warnings.append("RSS refresh returned no news in the requested window.")
                return (
                    self._stored_news_ids(root, since, target),
                    successful_sources,
                    failed_sources,
                )
            tagger = EntityTagger(stocks)
            items = [enrich_news_item(item, tagger) for item in result.items]
            path = root / "data" / "parquet" / "news.parquet"
            upsert_news(items, path)
            stored = read_news(path)
            dates = pd.to_datetime(stored["published_at"], utc=True).dt.tz_convert(PARIS).dt.date
            selected = dates.between(since, target)
            return (
                set(stored.loc[selected, "uuid"].astype(str)),
                successful_sources,
                failed_sources,
            )
        except (httpx.HTTPError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("RSS refresh failed: %s", exc)
            warnings.append(f"RSS refresh failed: {exc}")
            return set(), [], []

    def _filings(
        self,
        root: Path,
        stocks: list[Stock],
        since: date,
        target: date,
        warnings: list[str],
        *,
        quarter: tuple[int, int] | None = None,
        max_attachments: int = MAX_ATTACHMENTS,
    ) -> set[str]:
        verified = [stock for stock in stocks if stock.filings_coverage == "amf_verified"]
        missing = [stock.ticker for stock in stocks if stock.filings_coverage != "amf_verified"]
        if missing:
            warnings.append("AMF coverage not verified for: " + ", ".join(missing))
        if not verified:
            return set()
        path = root / "data" / "parquet" / "filings.parquet"
        existing = pd.read_parquet(path) if path.is_file() else pd.DataFrame()
        known = (
            dict(zip(existing["filing_id"].astype(str), existing["extraction_status"], strict=True))
            if not existing.empty
            else {}
        )
        selected_ids: set[str] = set()
        try:
            with InfoFinanciereProvider(
                raw_directory=root / "data" / "raw" / "filings",
                cache_path=root / "data" / "state" / "info_financiere_http_cache.json",
                ticker_by_isin={stock.isin: stock.ticker for stock in verified},
            ) as provider:
                filings = provider.list_filings([s.isin for s in verified], since, until=target)
                if quarter is not None:
                    filings = [
                        filing
                        for filing in filings
                        if quarterly_reporting_period(filing.title) == quarter
                    ]
                if not filings:
                    warnings.append(
                        "No matching official filings were found for the search window."
                    )
                filings.sort(key=lambda filing: filing.published_at, reverse=True)
                pending = [filing for filing in filings if filing.filing_id not in known]
                selected_ids.update(
                    filing.filing_id
                    for filing in filings
                    if known.get(filing.filing_id) == "extracted"
                )
                unprocessed = [
                    filing.filing_id
                    for filing in filings
                    if filing.filing_id in known and known[filing.filing_id] != "extracted"
                ]
                if unprocessed:
                    warnings.append(
                        "Previously stored filings not extracted: " + ", ".join(unprocessed)
                    )
                if len(pending) > max_attachments:
                    warnings.append(
                        f"Deferred {len(pending) - max_attachments} additional filings."
                    )
                for filing in pending[:max_attachments]:
                    try:
                        downloaded = provider.download(filing)
                        if self._store_filing(downloaded, root, warnings):
                            selected_ids.add(downloaded.filing_id)
                    except (httpx.HTTPError, OSError, RuntimeError, ValueError) as exc:
                        logger.warning("Filing %s refresh failed: %s", filing.filing_id, exc)
                        warnings.append(f"Filing {filing.filing_id} refresh failed: {exc}")
        except (httpx.HTTPError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("AMF refresh failed: %s", exc)
            warnings.append(f"AMF refresh failed: {exc}")
        return selected_ids

    def _store_filing(self, filing: Filing, root: Path, warnings: list[str]) -> bool:
        path = filing.raw_path
        if path is None:
            raise ValueError(f"Downloaded filing {filing.filing_id} has no raw path")
        reason = None
        if path.suffix.lower() != ".pdf":
            reason = "unsupported attachment format"
        elif path.stat().st_size > MAX_PDF_BYTES:
            reason = "PDF exceeds the size limit"
        else:
            with pymupdf.open(path) as document:
                if len(document) > MAX_PDF_PAGES:
                    reason = "PDF exceeds the page limit"
        if reason:
            upsert_filings(
                [filing.model_copy(update={"extraction_status": "deferred"})],
                root / "data" / "parquet" / "filings.parquet",
            )
            warnings.append(f"Filing {filing.filing_id} deferred: {reason}.")
            return False
        chunks = chunk_filing_pages(filing, extract_pdf_pages(path))
        upsert_filing_chunks(chunks, root / "data" / "parquet" / "filing_chunks.parquet")
        upsert_filings(
            [filing.model_copy(update={"extraction_status": "extracted"})],
            root / "data" / "parquet" / "filings.parquet",
        )
        return True
