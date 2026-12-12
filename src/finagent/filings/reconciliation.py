"""Reconcile AMF issuer names against the configured CAC 40 universe."""

import csv
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel

from finagent.filings.info_financiere import InfoFinanciereProvider
from finagent.filings.models import FilingIndexCandidate
from finagent.universe import (
    FilingsCoverage,
    Stock,
    update_filings_reconciliation,
)
from finagent.validation import normalize_company_name

IR_ONLY_ISINS = {
    "NL0000235190": "Airbus",
    "LU1598757687": "ArcelorMittal",
    "NL00150001Q9": "Stellantis",
}
REVIEW_COLUMNS = (
    "ticker",
    "name",
    "isin",
    "coverage",
    "note",
    "candidate_issuer_name",
    "candidate_title",
    "candidate_type",
    "candidate_subtype",
    "candidate_published_at",
    "candidate_record_id",
)


class IssuerReconciliation(BaseModel):
    """Reconciliation result for one universe company."""

    ticker: str
    name: str
    isin: str
    amf_issuer_name: str | None
    coverage: FilingsCoverage
    note: str
    candidates: list[FilingIndexCandidate]


def reconcile_company(
    stock: Stock,
    provider: InfoFinanciereProvider,
    *,
    explicitly_approved: bool = False,
    previously_approved: bool = False,
) -> IssuerReconciliation:
    """Compare exact-ISIN AMF candidates with the normalized universe name."""
    candidates = provider.search_issuer_candidates(stock.isin)
    if stock.isin in IR_ONLY_ISINS:
        candidate_names = list(dict.fromkeys(item.issuer_name for item in candidates))
        if not candidates:
            evidence = "the AMF index returned no exact-ISIN records"
        elif all(
            normalize_company_name(candidate_name) != normalize_company_name(stock.name)
            for candidate_name in candidate_names
        ):
            evidence = f"only legacy or mismatched issuer names were returned: {candidate_names}"
        else:
            evidence = "an exact-ISIN record exists, but the issuer was designated IR-only"
        return IssuerReconciliation(
            ticker=stock.ticker,
            name=stock.name,
            isin=stock.isin,
            amf_issuer_name=None,
            coverage="ir_only",
            note=f"User-designated IR-only; {evidence}.",
            candidates=candidates,
        )

    if explicitly_approved or previously_approved:
        if candidates:
            latest = max(
                candidates,
                key=lambda item: item.published_at or datetime.min.replace(tzinfo=UTC),
            )
            return IssuerReconciliation(
                ticker=stock.ticker,
                name=stock.name,
                isin=stock.isin,
                amf_issuer_name=latest.issuer_name,
                coverage="amf_verified",
                note=f"User-approved exact ISIN {stock.isin} after candidate review.",
                candidates=candidates,
            )
        if explicitly_approved:
            raise ValueError(
                f"Cannot approve {stock.ticker}: the AMF index has no exact-ISIN candidates"
            )

    latest_timestamp = max(
        (item.published_at or datetime.min.replace(tzinfo=UTC) for item in candidates),
        default=datetime.min.replace(tzinfo=UTC),
    )
    latest_candidates = [
        item
        for item in candidates
        if (item.published_at or datetime.min.replace(tzinfo=UTC)) == latest_timestamp
    ]
    matching = [
        item
        for item in latest_candidates
        if normalize_company_name(item.issuer_name) == normalize_company_name(stock.name)
    ]
    if matching:
        selected = max(
            matching,
            key=lambda item: item.published_at or datetime.min.replace(tzinfo=UTC),
        )
        return IssuerReconciliation(
            ticker=stock.ticker,
            name=stock.name,
            isin=stock.isin,
            amf_issuer_name=selected.issuer_name,
            coverage="amf_verified",
            note=f"Exact normalized issuer-name match on ISIN {stock.isin}.",
            candidates=candidates,
        )

    candidate_names = list(dict.fromkeys(item.issuer_name for item in candidates))
    note = (
        f"No exact normalized match among the latest AMF issuer records for ISIN {stock.isin}; "
        f"candidates: {candidate_names}."
        if candidates
        else f"No AMF index records found for ISIN {stock.isin}."
    )
    return IssuerReconciliation(
        ticker=stock.ticker,
        name=stock.name,
        isin=stock.isin,
        amf_issuer_name=candidate_names[0] if candidate_names else None,
        coverage="amf_unverified",
        note=note,
        candidates=candidates,
    )


def reconcile_universe(
    stocks: list[Stock],
    provider: InfoFinanciereProvider,
    universe_path: Path,
    review_path: Path,
    approved_isins: set[str] | None = None,
) -> list[IssuerReconciliation]:
    """Query each universe ISIN and persist reconciled statuses and review candidates."""
    requested_approvals = {isin.strip().upper() for isin in (approved_isins or set())}
    universe_isins = {stock.isin.upper() for stock in stocks}
    unknown_approvals = requested_approvals - universe_isins
    if unknown_approvals:
        raise ValueError(
            "Cannot approve ISINs outside the universe: " + ", ".join(sorted(unknown_approvals))
        )
    blocked_approvals = requested_approvals & IR_ONLY_ISINS.keys()
    if blocked_approvals:
        raise ValueError(
            "IR-only issuers cannot be approved for AMF ingestion: "
            + ", ".join(sorted(blocked_approvals))
        )

    results = []
    for stock in stocks:
        approval_note = stock.reconciliation_note or ""
        previously_approved = stock.filings_coverage == "amf_verified" and approval_note.startswith(
            "User-approved exact ISIN"
        )
        results.append(
            reconcile_company(
                stock,
                provider,
                explicitly_approved=stock.isin.upper() in requested_approvals,
                previously_approved=previously_approved,
            )
        )
    updates = {
        result.ticker: (result.amf_issuer_name, result.coverage, result.note) for result in results
    }
    update_filings_reconciliation(universe_path, updates)
    write_reconciliation_review(review_path, results)
    return results


def write_reconciliation_review(
    path: Path,
    results: list[IssuerReconciliation],
) -> None:
    """Write all non-verified companies and their exact-ISIN candidates for review."""
    rows: list[dict[str, str]] = []
    for result in results:
        if result.coverage == "amf_verified":
            continue
        candidates = result.candidates or [None]
        for candidate in candidates:
            rows.append(
                {
                    "ticker": result.ticker,
                    "name": result.name,
                    "isin": result.isin,
                    "coverage": result.coverage,
                    "note": result.note,
                    "candidate_issuer_name": candidate.issuer_name if candidate else "",
                    "candidate_title": candidate.title if candidate else "",
                    "candidate_type": candidate.information_type if candidate else "",
                    "candidate_subtype": candidate.subtype if candidate else "",
                    "candidate_published_at": (
                        candidate.published_at.isoformat()
                        if candidate and candidate.published_at
                        else ""
                    ),
                    "candidate_record_id": candidate.record_id if candidate else "",
                }
            )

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
            writer = csv.DictWriter(csv_file, fieldnames=REVIEW_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
