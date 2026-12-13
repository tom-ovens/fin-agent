"""FastAPI application for the one-screen search demo."""

from datetime import date
from pathlib import Path
from typing import Annotated
from urllib.parse import urljoin

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import TypeAdapter, ValidationError

from finagent.api.eval_models import (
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
    RevealItem,
    pooled_metrics,
)
from finagent.api.service import RetrievalService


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

    @app.get("/eval/legacy-metrics", response_model=MetricsResponse)
    def eval_legacy_metrics(variants: str = "bm25") -> MetricsResponse:
        return app.state.evaluation_service.metrics(parse_variants(variants, maximum=5))

    @app.get("/eval/metrics", response_model=PooledMetrics)
    def eval_metrics(variants: str = "bm25,dense_small,hybrid_small") -> PooledMetrics:
        return pooled_metrics(app.state.pool_service, parse_variants(variants, maximum=5))

    @app.get("/eval/progress", response_model=list[Progress])
    def eval_progress() -> list[Progress]:
        return app.state.pool_service.progress()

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
