"""Typed API models for the phase 5 search demo."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

SearchMode = Literal["bm25", "dense", "hybrid"]


class TickerSummary(BaseModel):
    ticker: str
    company_name: str | None = None
    document_count: int = Field(ge=0)
    passage_count: int = Field(ge=0)
    document_types: list[str]


class Alias(BaseModel):
    filing_id: str
    source_url: str


class SearchResult(BaseModel):
    chunk_id: str
    doc_id: str
    ticker: str
    doc_type: str
    source_type: str
    title: str | None = None
    published_at: datetime | None = None
    page_number: int | None = None
    section: str | None = None
    language: str
    score: float
    bm25_rank: int | None = None
    dense_rank: int | None = None
    snippet: str
    has_full_text: bool
    source_url: str
    source_link: str
    also_in: list[Alias]


class SearchResponse(BaseModel):
    query: str
    ticker: str
    mode: SearchMode
    requested_mode: SearchMode
    warnings: list[str]
    vectorized_tickers: int = Field(ge=0)
    vectorized_passages: int = Field(ge=0)
    results: list[SearchResult]


class ChunkDetail(BaseModel):
    chunk_id: str
    doc_id: str
    ticker: str
    doc_type: str
    source_type: str
    title: str | None = None
    published_at: datetime | None = None
    page_number: int | None = None
    section: str | None = None
    language: str
    text: str
    source_url: str
    source_link: str
    also_in: list[Alias]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    chunk_count: int = Field(ge=0)
    ticker_count: int = Field(ge=0)
    vectorized_passages: int = Field(ge=0)
