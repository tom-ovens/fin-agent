"""Idempotent Parquet storage for filing metadata and extracted page chunks."""

import json
import os
import tempfile
from pathlib import Path

import pandas as pd

from finagent.filings.models import Filing, FilingPageChunk

FILING_COLUMNS = tuple(Filing.model_fields)
CHUNK_COLUMNS = tuple(FilingPageChunk.model_fields)
FILING_KEY_COLUMNS = ("dissemination_code", "uin")
CHUNK_KEY_COLUMNS = ("filing_id", "page_number", "chunk_index")


def upsert_filings(filings: list[Filing], path: Path) -> int:
    """Insert or replace filing metadata by dissemination code and UIN."""
    incoming = pd.DataFrame([_filing_to_row(filing) for filing in filings], columns=FILING_COLUMNS)
    if path.exists():
        existing = pd.read_parquet(path)
        missing = set(FILING_COLUMNS) - set(existing.columns)
        if missing:
            raise ValueError(f"Stored filings are missing columns: {', '.join(sorted(missing))}")
        incoming = pd.concat([existing.loc[:, FILING_COLUMNS], incoming], ignore_index=True)
    if incoming.empty:
        return 0

    incoming["published_at"] = pd.to_datetime(incoming["published_at"], utc=True, errors="raise")
    incoming["fetched_at"] = pd.to_datetime(incoming["fetched_at"], utc=True, errors="raise")
    incoming = (
        incoming.drop_duplicates(subset=list(FILING_KEY_COLUMNS), keep="last")
        .sort_values(["published_at", "dissemination_code", "uin"])
        .reset_index(drop=True)
    )
    _write_parquet_atomically(incoming, path)
    return len(incoming)


def read_filings(path: Path) -> pd.DataFrame:
    """Read normalized filing metadata from Parquet."""
    return pd.read_parquet(path)


def upsert_filing_chunks(chunks: list[FilingPageChunk], path: Path) -> int:
    """Insert or replace extracted chunks by filing, page, and chunk index."""
    incoming = pd.DataFrame(
        [chunk.model_dump(mode="json") for chunk in chunks],
        columns=CHUNK_COLUMNS,
    )
    if path.exists():
        existing = pd.read_parquet(path)
        for column in ("section_title", "table_title", "structured_text"):
            if column not in existing.columns:
                existing[column] = None
        missing = set(CHUNK_COLUMNS) - set(existing.columns)
        if missing:
            raise ValueError(
                f"Stored filing chunks are missing columns: {', '.join(sorted(missing))}"
            )
        incoming = pd.concat([existing.loc[:, CHUNK_COLUMNS], incoming], ignore_index=True)
    if incoming.empty:
        return 0

    incoming["published_at"] = pd.to_datetime(incoming["published_at"], utc=True, errors="raise")
    incoming = (
        incoming.drop_duplicates(subset=list(CHUNK_KEY_COLUMNS), keep="last")
        .sort_values(["filing_id", "page_number", "chunk_index"])
        .reset_index(drop=True)
    )
    _write_parquet_atomically(incoming, path)
    return len(incoming)


def read_filing_chunks(path: Path) -> pd.DataFrame:
    """Read extracted filing page chunks from Parquet."""
    return pd.read_parquet(path)


def _filing_to_row(filing: Filing) -> dict[str, object]:
    row = filing.model_dump(mode="json")
    row["license_attribution"] = json.dumps(
        row["license_attribution"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return row


def _write_parquet_atomically(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        frame.to_parquet(temporary_path, index=False)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
