"""FastAPI application for the one-screen search demo."""

import re
import threading
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import TypeAdapter, ValidationError

from finagent.api.eval_models import (
    GoldCandidateReview,
    GoldCandidateReviewInput,
    GoldCandidates,
    MetricsResponse,
    NewQuestion,
    QuestionDetail,
    QuestionsResponse,
    QuestionSummary,
    Variant,
    Verdict,
    VerdictInput,
)
from finagent.api.evaluation import EvaluationService
from finagent.api.models import (
    ChunkDetail,
    HealthResponse,
    SearchMode,
    SearchResponse,
    TickerSummary,
)
from finagent.api.pooled import (
    Judgment,
    JudgmentInput,
    ManualInput,
    NextPassage,
    Pool,
    PooledMetrics,
    PoolRequest,
    PoolService,
    Progress,
    QuickReviewNext,
    QuickReviewQueue,
    RevealItem,
    pooled_metrics,
)
from finagent.api.service import RetrievalService
from finagent.assistant import (
    AssistantDataStatus,
    AssistantRequest,
    AssistantResponse,
    AssistantTicker,
    BriefRequest,
    CompanyPriceHistory,
    brief_evidence,
    brief_report,
    company_price_history,
    latest_price_date,
    question_evidence,
)
from finagent.brief_refresh import BriefRefresher
from finagent.brief_sources import BriefSourceRefresher
from finagent.filings.archive import read_filing_year_status, record_filing_year_status
from finagent.generation import OpenAIAnswerProvider, answer_with_evidence, summarize_daily_news
from finagent.market.yahoo import YahooFinanceProvider
from finagent.news.coverage import read_news_coverage, record_news_coverage
from finagent.retrieval.query import parse_reporting_period


def create_app(*, root: Path | None = None, service: RetrievalService | None = None) -> FastAPI:
    app = FastAPI(title="fin-agent search demo", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    app.state.retrieval_service = service or RetrievalService(root=root or Path.cwd())
    app.state.evaluation_service = EvaluationService(app.state.retrieval_service)
    app.state.pool_service = PoolService(app.state.evaluation_service)
    app.state.answer_provider = OpenAIAnswerProvider()
    market_provider = YahooFinanceProvider()
    app.state.brief_refresher = BriefRefresher(market_provider, factor_prices=market_provider)
    app.state.company_price_refresher = BriefRefresher(market_provider)
    app.state.question_refresher = BriefSourceRefresher()
    app.state.brief_lock = threading.Lock()

    def update_retrieval(retrieval: RetrievalService) -> None:
        app.state.retrieval_service = retrieval
        app.state.evaluation_service.retrieval = retrieval
        app.state.pool_service.retrieval = retrieval

    def parse_variants(value: str, *, maximum: int, allow_empty: bool = False) -> list[Variant]:
        if not value and allow_empty:
            return []
        try:
            variants = TypeAdapter(list[Variant]).validate_python(value.split(","))
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail="Invalid evaluation variant") from exc
        if not variants or len(variants) > maximum or len(set(variants)) != len(variants):
            raise HTTPException(
                status_code=422, detail=f"Select one to {maximum} distinct variants"
            )
        return variants

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return app.state.retrieval_service.health()

    def resolve_evidence_links(result: AssistantResponse, request: Request) -> AssistantResponse:
        for item in result.evidence:
            if item.source_link and item.source_link.startswith("/chunks/"):
                item.source_link = urljoin(str(request.base_url), item.source_link)
        return result

    @app.get("/assistant/tickers", response_model=list[AssistantTicker])
    def assistant_tickers() -> list[AssistantTicker]:
        return [
            AssistantTicker(ticker=stock.ticker, company_name=stock.name)
            for stock in sorted(
                app.state.retrieval_service.stocks.values(), key=lambda item: item.ticker
            )
        ]

    @app.get("/assistant/status", response_model=AssistantDataStatus)
    def assistant_data_status() -> AssistantDataStatus:
        today = datetime.now(ZoneInfo("Europe/Paris")).date()
        return AssistantDataStatus(
            latest_price_date=latest_price_date(app.state.retrieval_service.root, today)
        )

    @app.get("/assistant/price-history", response_model=CompanyPriceHistory)
    def assistant_price_history(ticker: str, as_of: date) -> CompanyPriceHistory:
        ticker = ticker.strip().upper()
        if ticker not in app.state.retrieval_service.stocks:
            raise HTTPException(status_code=422, detail=f"Unknown universe ticker: {ticker}")
        if not date(1970, 1, 1) <= as_of <= date(2099, 12, 31):
            raise HTTPException(status_code=422, detail="Invalid as-of date")
        try:
            with app.state.brief_lock:
                root = app.state.retrieval_service.root
                warnings = app.state.company_price_refresher.refresh_company_prices(
                    root, ticker, as_of
                )
                return company_price_history(app.state.retrieval_service, ticker, as_of, warnings)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/assistant/answer", response_model=AssistantResponse)
    def answer_question(options: AssistantRequest, request: Request) -> AssistantResponse:
        try:
            evidence, warnings = question_evidence(app.state.retrieval_service, options)
            baseline = date(2023, 1, 1)
            since = max(baseline, date(1970, 1, 1))
            target = options.as_of
            with app.state.brief_lock:
                retrieval = app.state.retrieval_service
                retrieval, refresh_warnings = app.state.question_refresher.refresh_question_filings(
                    retrieval,
                    options.ticker.upper(),
                    since,
                    target,
                    quarter=None,
                    max_attachments=100,
                )
                update_retrieval(retrieval)
                evidence, warnings = question_evidence(retrieval, options)
                warnings.extend(refresh_warnings)
            stock = app.state.retrieval_service.stocks[options.ticker.upper()]
            result = answer_with_evidence(
                f"As of {options.as_of}: For {stock.name} ({stock.ticker}), {options.question}",
                evidence,
                warnings,
                generate=options.generate,
                provider=app.state.answer_provider,
                language=options.language,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return resolve_evidence_links(result, request)

    @app.post("/assistant/brief", response_model=AssistantResponse)
    def daily_brief(options: BriefRequest, request: Request) -> AssistantResponse:
        try:
            with app.state.brief_lock:
                actual_date, retrieval, warnings = app.state.brief_refresher.prepare(
                    app.state.retrieval_service, options.date
                )
                update_retrieval(retrieval)
            evidence, brief_warnings = (
                brief_evidence(retrieval, actual_date) if actual_date else ([], [])
            )
            warnings.extend(brief_warnings)
            result = answer_with_evidence(
                f"Write a concise, human-readable daily market summary for {actual_date} in "
                "connected prose, not a list of every stock. Consider all supplied price changes "
                "and use company names. Highlight every available absolute 60-return "
                "z-score above 2, including negative scores, and clearly distinguish missing scores. "
                "Include relevant CAC 40 index, VIX, EUR/USD and Brent observations from the "
                "supplied factor evidence, noting the observation date if it is not the report day. "
                "Their market closing times may differ. "
                "Discuss CAC 40 companies and relevant market-wide developments only; do not "
                "discuss non-CAC 40 companies even if mentioned in sources. Prioritize news "
                "and filings for the largest and unusual moves, including relevant earlier "
                "news in the supplied seven-day window, citing evidence for each claim. "
                "If the evidence does not explain a move, say so. "
                "Do not infer causation from timing or company mention. "
                "A separate section will summarize report-day news, so focus this section "
                "on market moves and relevant news or filings. "
                "News is automatically filtered for relevance, not ranked by importance.",
                evidence,
                warnings,
                generate=options.generate,
                provider=app.state.answer_provider,
                language=options.language,
            )
            result.requested_date = options.date
            result.effective_date = actual_date
            if actual_date:
                coverage_path = (
                    app.state.retrieval_service.root / "data" / "state" / "news-coverage.sqlite3"
                )
                coverage = read_news_coverage(coverage_path, actual_date)
                report_day_news = any(
                    item.kind == "news"
                    and item.published_at is not None
                    and datetime.fromisoformat(item.published_at)
                    .astimezone(ZoneInfo("Europe/Paris"))
                    .date()
                    == actual_date
                    for item in evidence
                )
                if coverage.status == "none" and report_day_news:
                    coverage = record_news_coverage(
                        coverage_path,
                        actual_date,
                        "full"
                        if actual_date < datetime.now(ZoneInfo("Europe/Paris")).date()
                        else "partial",
                        ingested_at=datetime.now(UTC),
                        successful_sources=coverage.successful_sources,
                        failed_sources=coverage.failed_sources,
                        detail="Stored matching news exists, but live end-of-day completeness is unconfirmed.",
                    )
                result.news_coverage = coverage
                if coverage.status == "none":
                    has_stored_news = any(item.kind == "news" for item in evidence)
                    if has_stored_news:
                        result.warnings.append(
                            "Live news ingestion succeeded for no enabled feed, but previously "
                            "stored matching news is shown; coverage for this report day remains unavailable."
                        )
                    else:
                        result.warnings.append(
                            "News coverage is unavailable: no enabled news feed was successfully "
                            "ingested for this report day."
                        )
                elif coverage.status == "partial":
                    result.warnings.append(
                        "News coverage is partial: the news feeds were ingested during the "
                        "day or an enabled source was unavailable."
                    )
            if actual_date and evidence:
                result.brief = brief_report(retrieval, actual_date, evidence)
                daily_news_ids = set(result.brief.market_news_ids)
                summarize_daily_news(
                    result,
                    [item for item in evidence if item.id in daily_news_ids],
                    actual_date,
                    provider=app.state.answer_provider,
                    language=options.language,
                )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return resolve_evidence_links(result, request)

    @app.get("/tickers", response_model=list[TickerSummary])
    def tickers() -> list[TickerSummary]:
        return app.state.retrieval_service.tickers()

    @app.get("/search", response_model=SearchResponse)
    def search(
        request: Request,
        q: str = Query(min_length=1),
        ticker: str = Query(min_length=1),
        doc_type: str | None = None,
        as_of: date | None = None,
        mode: SearchMode = "bm25",
        k: int = Query(default=5, ge=1, le=50),
    ) -> SearchResponse:
        response = app.state.retrieval_service.search(
            query=q,
            ticker=ticker,
            doc_type=doc_type,
            as_of=as_of,
            mode=mode,
            k=k,
        )
        for result in response.results:
            if result.source_link.startswith("/chunks/"):
                result.source_link = urljoin(str(request.base_url), result.source_link)
        return response

    @app.get("/chunks/{chunk_id}", response_model=ChunkDetail)
    def chunk_detail(chunk_id: str, request: Request) -> ChunkDetail:
        detail = app.state.retrieval_service.chunk_detail(chunk_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Chunk not found")
        if detail.source_link.startswith("/chunks/"):
            detail.source_link = urljoin(str(request.base_url), detail.source_link)
        return detail

    @app.get("/chunks/{chunk_id}/source")
    def source_document(chunk_id: str) -> FileResponse:
        path = app.state.retrieval_service.local_source_path(chunk_id)
        if path is None:
            raise HTTPException(status_code=404, detail="Local source document not available")
        is_pdf = path.suffix.lower() == ".pdf"
        return FileResponse(
            path,
            media_type="application/pdf" if is_pdf else "application/zip",
            filename=path.name,
            content_disposition_type="inline" if is_pdf else "attachment",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @app.get("/eval/questions", response_model=QuestionsResponse)
    def eval_questions(
        reviewed: bool | None = None,
        empty_gold: bool | None = None,
        question_type: str | None = Query(default=None, alias="type"),
        language: str | None = None,
        failing: bool = False,
        variant: Variant = "bm25",
    ) -> QuestionsResponse:
        return app.state.evaluation_service.list_questions(
            reviewed=reviewed,
            empty_gold=empty_gold,
            question_type=question_type,
            language=language,
            failing=failing,
            variant=variant,
        )

    @app.post("/eval/questions", response_model=QuestionSummary, status_code=201)
    def add_eval_question(question: NewQuestion) -> QuestionSummary:
        try:
            return app.state.evaluation_service.save_question(question)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/eval/verdicts", response_model=Verdict, status_code=201)
    def add_eval_verdict(verdict: VerdictInput) -> Verdict:
        try:
            return app.state.evaluation_service.save_verdict(verdict)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/eval/gold-candidates/reviews", response_model=GoldCandidateReview, status_code=201)
    def review_gold_candidate(review: GoldCandidateReviewInput) -> GoldCandidateReview:
        try:
            return app.state.evaluation_service.save_candidate_review(review)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/eval/gold-candidates/{question_id}", response_model=GoldCandidates)
    def generate_gold_candidates(question_id: str) -> GoldCandidates:
        try:
            question = app.state.evaluation_service.get_question(question_id)
            if question is None:
                raise KeyError(question_id)
            target = question.as_of_date or datetime.now(ZoneInfo("Europe/Paris")).date()
            question_years = [int(value) for value in re.findall(r"\b20\d{2}\b", question.question)]
            parsed_period = parse_reporting_period(question.question)
            period_year_match = re.search(r"\b20\d{2}\b", parsed_period) if parsed_period else None
            target_year = (
                question_years[0]
                if question_years
                else int(period_year_match.group())
                if period_year_match
                else target.year
            )
            comparison_years = [value for value in question_years if value < target_year]
            start_year = min(comparison_years) if comparison_years else target_year
            end_year = target_year
            start_year = max(2023, start_year)
            end_year = min(end_year, target.year)

            state_path = (
                app.state.retrieval_service.root / "data" / "state" / "filings-archive.sqlite3"
            )
            retrieval = app.state.retrieval_service
            for year in range(start_year, end_year + 1):
                if read_filing_year_status(state_path, question.ticker, year) == "complete":
                    continue
                year_start = date(year, 1, 1)
                year_end = date(year, 12, 31)
                target_end = min(year_end, target)
                if target_end < year_start:
                    continue
                with app.state.brief_lock:
                    retrieval, refresh_warnings = (
                        app.state.question_refresher.refresh_question_filings(
                            retrieval,
                            question.ticker,
                            year_start,
                            target_end,
                            quarter=None,
                            max_attachments=100,
                        )
                    )
                    update_retrieval(retrieval)
                status = (
                    "partial"
                    if any(
                        "Deferred" in warning
                        or "not extracted" in warning
                        or "refresh failed" in warning
                        or "AMF refresh failed" in warning
                        for warning in refresh_warnings
                    )
                    else "complete"
                )
                record_filing_year_status(
                    state_path,
                    question.ticker,
                    year,
                    status=status,
                    checked_at=datetime.now(UTC),
                )
            return app.state.evaluation_service.gold_candidates(question_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc

    @app.get("/eval/legacy-metrics", response_model=MetricsResponse)
    def eval_legacy_metrics(variants: str = "bm25") -> MetricsResponse:
        return app.state.evaluation_service.metrics(parse_variants(variants, maximum=5))

    @app.get("/eval/metrics", response_model=PooledMetrics)
    def eval_metrics(variants: str = "bm25,dense_small,hybrid_small") -> PooledMetrics:
        return pooled_metrics(app.state.pool_service, parse_variants(variants, maximum=5))

    @app.get("/eval/progress", response_model=list[Progress])
    def eval_progress() -> list[Progress]:
        return app.state.pool_service.progress()

    @app.post("/eval/quick-review", response_model=QuickReviewQueue, status_code=201)
    def create_quick_review() -> QuickReviewQueue:
        try:
            return app.state.pool_service.create_quick_queue()
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/eval/quick-review/next", response_model=QuickReviewNext | None)
    def next_quick_review(
        request: Request, skip: Annotated[list[str] | None, Query()] = None
    ) -> QuickReviewNext | None:
        try:
            result = app.state.pool_service.quick_next(set(skip or []))
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if result and result.passage and result.passage.source_link.startswith("/chunks/"):
            result.passage.source_link = urljoin(str(request.base_url), result.passage.source_link)
        return result

    @app.post("/eval/pools/{question_id}", response_model=Pool, status_code=201)
    def build_pool(question_id: str, options: PoolRequest) -> Pool:
        try:
            return app.state.pool_service.build(question_id, options)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/eval/pools/{question_id}/manual", response_model=Pool, status_code=201)
    def manual_pool(question_id: str, data: ManualInput) -> Pool:
        try:
            return app.state.pool_service.manual(question_id, data.chunk_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/eval/judging/next", response_model=NextPassage)
    def next_judgment(
        request: Request,
        question_id: str = Query(min_length=1),
        skip: Annotated[list[str] | None, Query()] = None,
    ) -> NextPassage:
        try:
            result = app.state.pool_service.next(question_id, set(skip or []))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if result.passage and result.passage.source_link.startswith("/chunks/"):
            result.passage.source_link = urljoin(str(request.base_url), result.passage.source_link)
        return result

    @app.get("/eval/judging/{question_id}/reveal", response_model=list[RevealItem])
    def reveal(question_id: str) -> list[RevealItem]:
        try:
            return app.state.pool_service.reveal(question_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.post("/eval/judgments", response_model=Judgment, status_code=201)
    def judge(data: JudgmentInput) -> Judgment:
        try:
            return app.state.pool_service.judge(data)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Question not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/eval/questions/{question_id}", response_model=QuestionDetail)
    def eval_question_detail(
        question_id: str, request: Request, variants: str = "bm25"
    ) -> QuestionDetail:
        selected = parse_variants(variants, maximum=3, allow_empty=True)
        question = app.state.evaluation_service.get_question(question_id)
        if question is None:
            raise HTTPException(status_code=404, detail="Question not found")
        detail = app.state.evaluation_service.detail(question, selected)
        for chunk in detail.gold:
            if chunk.source_link.startswith("/chunks/"):
                chunk.source_link = urljoin(str(request.base_url), chunk.source_link)
        for variant in detail.variants:
            for result in variant.results:
                if result.source_link.startswith("/chunks/"):
                    result.source_link = urljoin(str(request.base_url), result.source_link)
        return detail

    return app


app = create_app()
