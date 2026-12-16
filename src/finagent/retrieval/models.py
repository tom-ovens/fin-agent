"""Pydantic models for retrieval chunks and source aliases."""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

CHUNKER_VERSION = "passage-v1"


class RetrievalChunk(BaseModel):
    """One normalized, citation-ready text passage."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str = Field(min_length=1)
    parent_chunk_ids: list[str] = Field(default_factory=list)
    source_type: Literal[
        "filing",
        "news",
        "results_pdf",
        "annual_report_esef",
    ]
    ticker: str | None = None
    isin: str | None = None
    doc_type: str
    published_at: datetime | None = None
    reporting_period: str | None = None
    language: str
    page_number: int | None = Field(default=None, ge=0)
    page_label: str | None = None
    source_url: str
    source_locator: str
    attachment_hash: str | None = None
    chunk_content_hash: str = Field(min_length=1)
    chunker_version: str = CHUNKER_VERSION
    text: str
    low_text: bool = False
    is_boilerplate_candidate: bool = False
    section_title: str | None = None
    parent_context: str | None = None

    @field_validator("published_at")
    @classmethod
    def require_aware_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Retrieval publication timestamps must be timezone-aware")
        return value.astimezone(UTC)


class ChunkSource(BaseModel):
    """One source/citation alias for a deduplicated retrieval chunk."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str = Field(min_length=1)
    source_record_id: str = Field(min_length=1)
    ticker: str | None = None
    isin: str | None = None
    doc_type: str
    published_at: datetime | None = None
    source_url: str
    source_locator: str


class ChunkEmbedding(BaseModel):
    """A cached vector record for one model and exact chunk text."""

    model_config = ConfigDict(frozen=True)

    model_id: str = Field(min_length=1)
    chunk_content_hash: str = Field(min_length=1)
    dimensions: int = Field(ge=1)
    vector: list[float]
