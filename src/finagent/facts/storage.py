"""Idempotent Parquet storage for raw and mapped XBRL facts."""

import json
import os
import tempfile
from pathlib import Path

import pandas as pd

from finagent.facts.models import FinancialFact

FACT_COLUMNS = tuple(FinancialFact.model_fields)
FACT_KEY_COLUMNS = ("fact_id",)


def upsert_xbrl_facts(
    facts: list[FinancialFact],
    path: Path,
    replace_source_filing_ids: set[str] | None = None,
) -> int:
    """Upsert facts, optionally replacing all stored rows for selected filings."""
    incoming = pd.DataFrame(
        [_fact_to_row(fact) for fact in facts],
        columns=FACT_COLUMNS,
    )
    if path.exists():
        existing = pd.read_parquet(path)
        missing = set(FACT_COLUMNS) - set(existing.columns)
        if missing:
            raise ValueError(f"Stored XBRL facts are missing columns: {', '.join(sorted(missing))}")
        if replace_source_filing_ids:
            existing = existing.loc[~existing["source_filing_id"].isin(replace_source_filing_ids)]
        incoming = pd.concat([existing.loc[:, FACT_COLUMNS], incoming], ignore_index=True)
    if incoming.empty:
        if path.exists() and replace_source_filing_ids:
            _write_parquet_atomically(incoming, path)
        return 0

    incoming = (
        incoming.drop_duplicates(subset=list(FACT_KEY_COLUMNS), keep="last")
        .sort_values(["ticker", "period_end", "metric", "fact_id"], na_position="last")
        .reset_index(drop=True)
    )
    _write_parquet_atomically(incoming, path)
    return len(incoming)


def read_xbrl_facts(path: Path) -> pd.DataFrame:
    """Read an XBRL facts Parquet dataset."""
    return pd.read_parquet(path)


def _fact_to_row(fact: FinancialFact) -> dict[str, object]:
    row = fact.model_dump(mode="python")
    row["dimensions"] = json.dumps(fact.dimensions, sort_keys=True, separators=(",", ":"))
    row["source_fact_ids"] = json.dumps(fact.source_fact_ids, separators=(",", ":"))
    row["source_locators"] = json.dumps(fact.source_locators, separators=(",", ":"))
    row["source_details"] = json.dumps(fact.source_details, sort_keys=True, separators=(",", ":"))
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
