from datetime import UTC, date, datetime
from types import SimpleNamespace

import pymupdf
from typer.testing import CliRunner

from finagent import cli
from finagent.filings.info_financiere import MissingFilingAttachmentError
from finagent.filings.models import Filing, LicenseAttribution

runner = CliRunner()


def test_ingest_filings_downloads_only_verified_issuers_and_extracts_pdf(
    monkeypatch,
    tmp_path,
):
    source_pdf = tmp_path / "source.pdf"
    document = pymupdf.open()
    document.new_page().insert_text(
        (72, 72),
        "Air Liquide H1 results with enough text to pass the low text threshold.",
    )
    document.save(source_pdf)
    document.close()
    stored_filings = []
    stored_chunks = []

    class FakeProvider:
        def __init__(self, *, ticker_by_isin):
            self.ticker_by_isin = ticker_by_isin
            self.skipped_type_counts = {"Ongoing regulated information / Voting rights": 2}

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def list_filings(self, isins, since):
            assert isins == ["FR0000120073"]
            assert since == date(2025, 1, 1)
            missing_filing = _filing().model_copy(
                update={
                    "filing_id": "AMF:404_20250730",
                    "record_id": "record-404",
                    "uin": "404_20250730",
                    "attachment_url": "https://files.example.test/missing.pdf",
                    "attachment_filename": "missing.pdf",
                    "license_attribution": _filing().license_attribution.model_copy(
                        update={
                            "download_url": "https://files.example.test/missing.pdf",
                            "filename": "missing.pdf",
                        }
                    ),
                }
            )
            return [missing_filing, _filing()]

        def download(self, filing):
            if filing.filing_id == "AMF:404_20250730":
                raise MissingFilingAttachmentError(filing.filing_id, filing.attachment_url)
            return filing.model_copy(update={"raw_path": source_pdf})

    monkeypatch.setattr(
        cli,
        "_load_universe",
        lambda: [
            SimpleNamespace(
                ticker="AI.PA",
                isin="FR0000120073",
                filings_coverage="amf_verified",
            ),
            SimpleNamespace(
                ticker="AIR.PA",
                isin="NL0000235190",
                filings_coverage="ir_only",
            ),
        ],
    )
    monkeypatch.setattr(cli, "InfoFinanciereProvider", FakeProvider)
    monkeypatch.setattr(cli, "FILINGS_PATH", tmp_path / "filings.parquet")
    monkeypatch.setattr(cli, "FILING_CHUNKS_PATH", tmp_path / "chunks.parquet")
    monkeypatch.setattr(
        cli,
        "upsert_filings",
        lambda filings, path: stored_filings.extend(filings) or len(filings),
    )
    monkeypatch.setattr(
        cli,
        "upsert_filing_chunks",
        lambda chunks, path: stored_chunks.extend(chunks) or len(chunks),
    )

    result = runner.invoke(cli.app, ["ingest-filings", "--since", "2025-01-01"])

    assert result.exit_code == 0
    assert len(stored_filings) == 2
    assert stored_filings[0].raw_path is None
    assert stored_filings[0].extraction_status == "pending"
    assert stored_filings[1].extraction_status == "extracted"
    assert stored_chunks
    assert all(chunk.ticker == "AI.PA" for chunk in stored_chunks)
    assert "Skipped unsupported AMF type (2)" in result.output
    assert "HTTP 404" in result.output
    assert "retained for retry" in result.output


def test_ingest_filings_rejects_ir_only_issuer(monkeypatch):
    monkeypatch.setattr(
        cli,
        "_load_universe",
        lambda: [
            SimpleNamespace(
                ticker="AIR.PA",
                isin="NL0000235190",
                filings_coverage="ir_only",
            )
        ],
    )

    result = runner.invoke(
        cli.app,
        [
            "ingest-filings",
            "--since",
            "2025-01-01",
            "--isin",
            "NL0000235190",
        ],
    )

    assert result.exit_code == 2
    assert "Only AMF-verified issuers can be ingested" in result.output


def _filing() -> Filing:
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
        license_attribution=LicenseAttribution(
            dataset="AMF test dataset",
            download_url="https://files.example.test/report.pdf",
            filename="report.pdf",
            file_date=date(2025, 7, 30),
        ),
    )
