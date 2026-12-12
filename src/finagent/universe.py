"""Load and validate the CAC 40 stock universe."""

import csv
import os
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

UNIVERSE_PATH = Path(__file__).resolve().parents[2] / "data" / "universe" / "cac40.csv"
EXPECTED_TICKER_COUNT = 40
REQUIRED_COLUMNS = {"ticker", "name", "isin", "sector", "aliases"}
FilingsCoverage = Literal["amf_verified", "amf_unverified", "ir_only"]


class Stock(BaseModel):
    """A listed company in the configured market universe."""

    model_config = ConfigDict(frozen=True)

    ticker: str = Field(min_length=1)
    name: str = Field(min_length=1)
    isin: str = Field(min_length=1)
    sector: str = Field(min_length=1)
    aliases: list[str] = Field(default_factory=list)
    exclude_patterns: list[str] = Field(default_factory=list)
    marketaux_symbol: str | None = None
    amf_issuer_name: str | None = None
    filings_coverage: FilingsCoverage = "amf_unverified"
    reconciliation_note: str | None = None
    legal_name: str | None = None
    legal_name_source: str | None = None


def load_universe(path: Path = UNIVERSE_PATH) -> list[Stock]:
    """Load the official 40-stock universe from a CSV file."""
    if not path.is_file():
        raise FileNotFoundError(f"Universe file not found: {path}")

    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        if reader.fieldnames is None:
            raise ValueError("Universe CSV must include a header row")

        missing_columns = REQUIRED_COLUMNS - set(reader.fieldnames)
        if missing_columns:
            raise ValueError(
                f"Universe CSV is missing columns: {', '.join(sorted(missing_columns))}"
            )

        stocks = [
            Stock(
                ticker=(row["ticker"] or "").strip(),
                name=(row["name"] or "").strip(),
                isin=(row["isin"] or "").strip(),
                sector=(row["sector"] or "").strip(),
                aliases=[
                    alias.strip() for alias in (row["aliases"] or "").split("|") if alias.strip()
                ],
                exclude_patterns=[
                    pattern.strip()
                    for pattern in (row.get("exclude_patterns") or "").split(";")
                    if pattern.strip()
                ],
                marketaux_symbol=(row.get("marketaux_symbol") or "").strip() or None,
                amf_issuer_name=(row.get("amf_issuer_name") or "").strip() or None,
                filings_coverage=(row.get("filings_coverage") or "").strip() or "amf_unverified",
                reconciliation_note=(row.get("reconciliation_note") or "").strip() or None,
                legal_name=(row.get("legal_name") or "").strip() or None,
                legal_name_source=(row.get("legal_name_source") or "").strip() or None,
            )
            for row in reader
        ]

    if len(stocks) != EXPECTED_TICKER_COUNT:
        raise ValueError(
            f"Universe must contain exactly {EXPECTED_TICKER_COUNT} stocks; found {len(stocks)}"
        )

    tickers = [stock.ticker for stock in stocks]
    if len(tickers) != len(set(tickers)):
        raise ValueError("Universe contains duplicate tickers")

    return stocks


def update_marketaux_symbols(
    path: Path,
    symbols_by_ticker: Mapping[str, str],
    clear_tickers: set[str] | None = None,
) -> None:
    """Add resolved Marketaux symbols while preserving the other CSV columns."""
    load_universe(path)
    clear_tickers = clear_tickers or set()
    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    if "marketaux_symbol" not in fieldnames:
        fieldnames.append("marketaux_symbol")
    for row in rows:
        if row["ticker"] in clear_tickers:
            row["marketaux_symbol"] = ""
        symbol = symbols_by_ticker.get(row["ticker"])
        if symbol is not None:
            if not symbol.strip():
                raise ValueError(f"Marketaux symbol for {row['ticker']} cannot be empty")
            row["marketaux_symbol"] = symbol.strip()
        row.setdefault("marketaux_symbol", "")

    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        with temporary_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


def update_filings_reconciliation(
    path: Path,
    updates: Mapping[str, tuple[str | None, FilingsCoverage, str]],
) -> None:
    """Persist reviewed AMF names and coverage states without changing other columns."""
    load_universe(path)
    with path.open(encoding="utf-8-sig", newline="") as csv_file:
        reader = csv.DictReader(csv_file)
        fieldnames = list(reader.fieldnames or [])
        rows = list(reader)

    for column in ("amf_issuer_name", "filings_coverage", "reconciliation_note"):
        if column not in fieldnames:
            fieldnames.append(column)
    for row in rows:
        update = updates.get(row["ticker"])
        if update is None:
            row.setdefault("amf_issuer_name", "")
            row.setdefault("filings_coverage", "amf_unverified")
            row.setdefault("reconciliation_note", "")
            continue
        amf_issuer_name, coverage, note = update
        row["amf_issuer_name"] = amf_issuer_name or ""
        row["filings_coverage"] = coverage
        row["reconciliation_note"] = note

    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        with temporary_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()


class SymbolReview(BaseModel):
    """An unverified Marketaux candidate for manual review."""

    ticker: str
    name: str
    isin: str
    candidate_symbol: str
    candidate_name: str
    candidate_type: str
    candidate_country: str
    reason: str


SYMBOL_REVIEW_COLUMNS = (
    "ticker",
    "name",
    "isin",
    "candidate_symbol",
    "candidate_name",
    "candidate_type",
    "candidate_country",
    "reason",
)


def write_symbol_review(path: Path, reviews: list[SymbolReview]) -> None:
    """Write ambiguous resolver candidates to a review CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        with temporary_path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=SYMBOL_REVIEW_COLUMNS)
            writer.writeheader()
            writer.writerows(review.model_dump() for review in reviews)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
