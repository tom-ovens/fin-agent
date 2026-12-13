"""FastAPI application for the one-screen search demo."""

from datetime import date
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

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
        q: str = Query(min_length=1),
        ticker: str = Query(min_length=1),
        doc_type: str | None = None,
        as_of: date | None = None,
        mode: SearchMode = "bm25",
        k: int = Query(default=5, ge=1, le=50),
    ) -> SearchResponse:
        return app.state.retrieval_service.search(
            query=q,
            ticker=ticker,
            doc_type=doc_type,
            as_of=as_of,
            mode=mode,
            k=k,
        )

    @app.get("/chunks/{chunk_id}", response_model=ChunkDetail)
    def chunk_detail(chunk_id: str) -> ChunkDetail:
        detail = app.state.retrieval_service.chunk_detail(chunk_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="Chunk not found")
        return detail

    return app


app = create_app()
