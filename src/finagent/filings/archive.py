"""Persistent completeness state for per-company filing archives."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Literal

FilingArchiveStatus = Literal["pending", "complete", "partial"]


def read_filing_archive(
    path: Path,
    ticker: str,
) -> tuple[str, date | None, datetime | None, int]:
    if not path.is_file():
        return "pending", None, None, 0
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS filing_archive_status (
                ticker TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                earliest_date TEXT,
                latest_checked_at TEXT,
                pending_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        row = connection.execute(
            """
            SELECT status, earliest_date, latest_checked_at, pending_count
            FROM filing_archive_status
            WHERE ticker = ?
            """,
            (ticker,),
        ).fetchone()
    if row is None:
        return "pending", None, None, 0
    earliest = date.fromisoformat(row[1]) if row[1] else None
    checked = datetime.fromisoformat(row[2]) if row[2] else None
    return str(row[0]), earliest, checked, int(row[3])


def record_filing_archive(
    path: Path,
    ticker: str,
    *,
    status: FilingArchiveStatus,
    earliest_date: date,
    latest_checked_at: datetime,
    pending_count: int,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS filing_archive_status (
                ticker TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                earliest_date TEXT,
                latest_checked_at TEXT,
                pending_count INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        connection.execute(
            """
            INSERT INTO filing_archive_status (
                ticker, status, earliest_date, latest_checked_at, pending_count
            ) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(ticker) DO UPDATE SET
                status = excluded.status,
                earliest_date = excluded.earliest_date,
                latest_checked_at = excluded.latest_checked_at,
                pending_count = excluded.pending_count
            """,
            (
                ticker,
                status,
                earliest_date.isoformat(),
                latest_checked_at.isoformat(),
                pending_count,
            ),
        )
