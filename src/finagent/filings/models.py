"""Typed models for filing metadata, attribution, and page chunks."""

from datetime import UTC, date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FilingDocType = Literal[
    "annual_report",
    "half_year_report",
    "results_release",
    "registration_document",
]


class LicenseAttribution(BaseModel):
    """Open Licence attribution details for a downloaded attachment."""

    dataset: str
    download_url: str
    filename: str
    file_date: date


class Filing(BaseModel):
    """Normalized AMF/Info-Financiere filing metadata."""

    model_config = ConfigDict(frozen=True)

    filing_id: str = Field(min_length=1)
    record_id: str = Field(min_length=1)
    dissemination_code: str = Field(min_length=1)
    uin: str = Field(min_length=1)
    issuer_name: str = Field(min_length=1)
    isin: str = Field(min_length=1)
    ticker: str | None = None
    doc_type: FilingDocType
    subtype: str | None = None
    title: str = Field(min_length=1)
    reporting_period: str | None = None
    published_at: datetime
    fetched_at: datetime
    metadata_url: str
    attachment_url: str
    attachment_filename: str = Field(min_length=1)
    media_type: str | None = None
    raw_path: Path | None = None
    content_hash: str | None = None
    status: str | None = None
    predecessor_id: str | None = None
    source: Literal["info_financiere"] = "info_financiere"
    license_attribution: LicenseAttribution
    extraction_status: Literal["pending", "deferred", "extracted"] = "pending"

    @field_validator("published_at", "fetched_at")
    @classmethod
    def require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("filing timestamps must be timezone-aware")
        return value.astimezone(UTC)


class FilingPageChunk(BaseModel):
    """Text extracted from a physical PDF page, optionally split into chunks."""

    model_config = ConfigDict(frozen=True)

    filing_id: str = Field(min_length=1)
    ticker: str
    doc_type: FilingDocType
    reporting_period: str | None = None
    published_at: datetime
    page_number: int = Field(ge=1)
    page_label: str | None = None
    chunk_index: int = Field(ge=0)
    text: str
    source_url: str
    content_hash: str = Field(min_length=1)
    extractor: str
    extractor_version: str
    extraction_status: Literal["ok", "low_text"]
    section_title: str | None = None
    table_title: str | None = None
    structured_text: str | None = None

    @field_validator("published_at")
    @classmethod
    def require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("chunk publication timestamps must be timezone-aware")
        return value.astimezone(UTC)


class FilingIndexCandidate(BaseModel):
    """Small index-search result used for reconciliation and filtering."""

    record_id: str = Field(min_length=1)
    isin: str = Field(min_length=1)
    issuer_name: str = Field(min_length=1)
    title: str = ""
    information_type: str | None = None
    subtype: str | None = None
    published_at: datetime | None = None
    uin: str | None = None
    dissemination_code: str | None = None
    status: str | None = None
