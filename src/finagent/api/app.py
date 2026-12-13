"""FastAPI application for the one-screen search demo."""

from datetime import date
from pathlib import Path
from urllib.parse import urljoin

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from finagent.api.models import (
    ChunkDetail,
    HealthResponse,
    SearchMode,
    SearchResponse,
    TickerSummary,
)
from finagent.api.service import RetrievalService


def create_app(*, root: Path | None = None, service: RetrievalService | None = None) -> FastAPI:
    app = FastAPI(title="fin-agent search demo", version="0.1.0")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_methods=["GET"],
        allow_headers=["*"],
    )
    app.state.retrieval_service = service or RetrievalService(root=root or Path.cwd())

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

    return app


app = create_app()
