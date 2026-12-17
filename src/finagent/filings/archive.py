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


def read_filing_year_status(
    path: Path,
    ticker: str,
    year: int,
) -> str:
    """Read persisted filing-ingestion status for one company year."""
    if not path.is_file():
        return "pending"
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS filing_archive_year_status (
                ticker TEXT NOT NULL,
                year INTEGER NOT NULL,
                status TEXT NOT NULL,
                checked_at TEXT NOT NULL,
                PRIMARY KEY (ticker, year)
            )
            """
        )
        row = connection.execute(
            """
            SELECT status
            FROM filing_archive_year_status
            WHERE ticker = ? AND year = ?
            """,
            (ticker, year),
        ).fetchone()
    return str(row[0]) if row else "pending"


def record_filing_year_status(
    path: Path,
    ticker: str,
    year: int,
    *,
    status: Literal["complete", "partial", "pending"],
    checked_at: datetime,
) -> None:
    """Persist one company's filing-ingestion status for a calendar year."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS filing_archive_year_status (
                ticker TEXT NOT NULL,
                year INTEGER NOT NULL,
                status TEXT NOT NULL,
                checked_at TEXT NOT NULL,
                PRIMARY KEY (ticker, year)
            )
            """
        )
        connection.execute(
            """
            INSERT INTO filing_archive_year_status (
                ticker, year, status, checked_at
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(ticker, year) DO UPDATE SET
                status = excluded.status,
                checked_at = excluded.checked_at
            """,
            (ticker, year, status, checked_at.isoformat()),
        )
