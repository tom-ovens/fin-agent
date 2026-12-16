"""Persistent, per-day news-ingestion coverage status."""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

NewsCoverageStatus = Literal["full", "partial", "none"]


class NewsCoverage(BaseModel):
    date: date
    status: NewsCoverageStatus
    ingested_at: datetime | None = None
    successful_sources: list[str] = Field(default_factory=list)
    failed_sources: list[str] = Field(default_factory=list)
    detail: str | None = None


def _connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS news_ingestion_coverage (
            date TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            ingested_at TEXT,
            successful_sources TEXT NOT NULL,
            failed_sources TEXT NOT NULL,
            detail TEXT
        )
        """
    )
    return connection


def record_news_coverage(
    path: Path,
    coverage_date: date,
    status: NewsCoverageStatus,
    *,
    ingested_at: datetime,
    successful_sources: list[str] | None = None,
    failed_sources: list[str] | None = None,
    detail: str | None = None,
    allow_downgrade: bool = False,
) -> NewsCoverage:
    """Persist coverage, never downgrading an explicit full record through partial refreshes."""
    successful_sources = sorted(set(successful_sources or []))
    failed_sources = sorted(set(failed_sources or []))
    with _connect(path) as connection:
        existing = connection.execute(
            "SELECT status FROM news_ingestion_coverage WHERE date = ?",
            (coverage_date.isoformat(),),
        ).fetchone()
        if (
            existing
            and existing[0] == "full"
            and status != "full"
            and not allow_downgrade
        ):
            status = "full"
        connection.execute(
            """
            INSERT INTO news_ingestion_coverage (
                date, status, ingested_at, successful_sources, failed_sources, detail
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(date) DO UPDATE SET
                status = excluded.status,
                ingested_at = excluded.ingested_at,
                successful_sources = excluded.successful_sources,
                failed_sources = excluded.failed_sources,
                detail = excluded.detail
            """,
            (
                coverage_date.isoformat(),
                status,
                ingested_at.isoformat(),
                json.dumps(successful_sources),
                json.dumps(failed_sources),
                detail,
            ),
        )
    return read_news_coverage(path, coverage_date)


def read_news_coverage(path: Path, coverage_date: date) -> NewsCoverage:
    if not path.exists():
        return NewsCoverage(date=coverage_date, status="none")
    with _connect(path) as connection:
        row = connection.execute(
            """
            SELECT status, ingested_at, successful_sources, failed_sources, detail
            FROM news_ingestion_coverage
            WHERE date = ?
            """,
            (coverage_date.isoformat(),),
        ).fetchone()
    if row is None:
        return NewsCoverage(date=coverage_date, status="none")
    ingested_at = datetime.fromisoformat(row[1]) if row[1] else None
    return NewsCoverage(
        date=coverage_date,
        status=row[0],
        ingested_at=ingested_at,
        successful_sources=json.loads(row[2]),
        failed_sources=json.loads(row[3]),
        detail=row[4],
    )
