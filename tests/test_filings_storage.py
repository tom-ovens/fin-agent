from datetime import UTC, date, datetime

import pandas as pd

from finagent.filings.models import Filing, FilingPageChunk, LicenseAttribution
from finagent.filings.storage import (
    read_filing_chunks,
    read_filings,
    upsert_filing_chunks,
    upsert_filings,
)
from finagent.universe import Stock
from finagent.validation import filings_coverage_report, validate_filings


def test_filing_metadata_upsert_is_idempotent_and_preserves_corrections(tmp_path):
    path = tmp_path / "filings.parquet"
    first = _filing(status="NEW")
    correction = _filing(status="COR", predecessor_id="AMF:previous")

    assert upsert_filings([first], path) == 1
    assert upsert_filings([correction], path) == 1
    assert upsert_filings([correction], path) == 1

    stored = read_filings(path)
    assert len(stored) == 1
    assert stored.iloc[0]["status"] == "COR"
    assert stored.iloc[0]["predecessor_id"] == "AMF:previous"
    assert '"download_url"' in stored.iloc[0]["license_attribution"]


def test_filing_chunk_upsert_uses_filing_page_and_part_key(tmp_path):
    path = tmp_path / "filing_chunks.parquet"
    first = _chunk("first text")
    replacement = _chunk("corrected extracted text")

    assert upsert_filing_chunks([first], path) == 1
    assert upsert_filing_chunks([replacement], path) == 1
    stored = read_filing_chunks(path)
    assert len(stored) == 1
    assert stored.iloc[0]["text"] == "corrected extracted text"
    assert stored.iloc[0]["page_number"] == 2


def test_validate_filings_checks_identity_universe_approval_and_page_numbers():
    verified = Stock(
        ticker="AI.PA",
        name="Air Liquide",
        isin="FR0000120073",
        sector="Industrials",
        filings_coverage="amf_verified",
    )
    ir_only = Stock(
        ticker="AIR.PA",
        name="Airbus",
        isin="NL0000235190",
        sector="Industrials",
        filings_coverage="ir_only",
    )
    filings = pd.DataFrame(
        [
            {
                "dissemination_code": "AMF",
                "uin": "123456_20250730",
                "isin": "FR0000120073",
                "ticker": "AI.PA",
                "doc_type": "results_release",
                "published_at": "2025-07-30T00:00:00Z",
                "filing_id": "AMF:123456_20250730",
                "content_hash": "shared-hash",
            },
            {
                "dissemination_code": "AMF",
                "uin": "123456_20250730",
                "isin": "NL0000235190",
                "ticker": "AIR.PA",
                "doc_type": "annual_report",
                "published_at": "2025-07-30T00:00:00Z",
                "filing_id": "AMF:123456_20250730",
                "content_hash": "shared-hash",
            },
        ]
    )
    chunks = pd.DataFrame([{"filing_id": "AMF:123456_20250730", "page_number": 0}])

    report = validate_filings(filings, chunks, [verified, ir_only])

    assert {issue.code for issue in report.issues} == {
        "duplicate_filing_identity",
        "duplicate_filing_content",
        "unapproved_filing_issuer",
        "invalid_filing_page_number",
    }


def test_coverage_report_includes_ir_only_as_not_covered():
    verified = Stock(
        ticker="AI.PA",
        name="Air Liquide",
        isin="FR0000120073",
        sector="Industrials",
        filings_coverage="amf_verified",
    )
    ir_only = Stock(
        ticker="AIR.PA",
        name="Airbus",
        isin="NL0000235190",
        sector="Industrials",
        filings_coverage="ir_only",
    )
    report = filings_coverage_report(
        pd.DataFrame(
            [
                {
                    "isin": verified.isin,
                    "doc_type": "annual_report",
                    "published_at": "2025-03-01T10:00:00Z",
                }
            ]
        ),
        [verified, ir_only],
    )

    assert report[0].coverage_status == "covered"
    assert report[0].filings_by_type == {"annual_report": 1}
    assert report[1].coverage_status == "not covered (IR-only)"
    assert report[1].filings_by_type == {}


def _filing(*, status: str, predecessor_id: str | None = None) -> Filing:
    return Filing(
        filing_id="AMF:123456_20250730",
        record_id="record-1",
        dissemination_code="AMF",
        uin="123456_20250730",
        issuer_name="Air Liquide",
        isin="FR0000120073",
        ticker="AI.PA",
        doc_type="results_release",
        subtype="Inside Information",
        title="Air Liquide H1 2025 results",
        reporting_period="H1 2025",
        published_at=datetime(2025, 7, 30, tzinfo=UTC),
        fetched_at=datetime(2025, 7, 31, tzinfo=UTC),
        metadata_url="https://api.example.test/records/record-1",
        attachment_url="https://files.example.test/report.pdf",
        attachment_filename="report.pdf",
        content_hash="abc123",
        status=status,
        predecessor_id=predecessor_id,
        license_attribution=LicenseAttribution(
            dataset="AMF test dataset",
            download_url="https://files.example.test/report.pdf",
            filename="report.pdf",
            file_date=date(2025, 7, 30),
        ),
    )


def _chunk(text: str) -> FilingPageChunk:
    filing = _filing(status="NEW")
    return FilingPageChunk(
        filing_id=filing.filing_id,
        ticker=filing.ticker or "",
        doc_type=filing.doc_type,
        reporting_period=filing.reporting_period,
        published_at=filing.published_at,
        page_number=2,
        chunk_index=0,
        text=text,
        source_url=filing.attachment_url,
        content_hash=filing.content_hash or "",
        extractor="PyMuPDF",
        extractor_version="2.2",
        extraction_status="ok",
    )
