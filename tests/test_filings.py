import csv
from datetime import UTC, date, datetime
from hashlib import sha256

import httpx
import pymupdf
import pytest

from finagent.filings.info_financiere import (
    API_URL,
    InfoFinanciereProvider,
    MissingFilingAttachmentError,
    classify_document_type,
    quarterly_reporting_period,
)
from finagent.filings.models import FilingIndexCandidate
from finagent.filings.pdf import chunk_filing_pages, extract_pdf_pages, inspect_pdf_page
from finagent.filings.reconciliation import reconcile_company, reconcile_universe
from finagent.universe import Stock, load_universe
from finagent.validation import normalize_company_name

ISIN = "FR0000120073"
INDEX_RECORD = {
    "recordid": "record-1",
    "identificationsociete_iso_cd_isi": ISIN,
    "identificationsociete_iso_nom_soc": "L'AIR LIQUIDE",
    "informationdeposee_inf_tit_inf": "Air Liquide H1 2025 results",
    "type_of_information": "Ongoing regulated information",
    "subtype_of_information": "Inside Information",
    "informationdeposee_inf_dat_emt": "2025-07-30T06:00:00+00:00",
    "uin_dat_mar": "2025-07-30T06:00:00+00:00",
    "uin_idt_uin": "123456_20250730",
    "identificationdiffuseur_idi_cod_dif": "AMF",
    "url_de_recuperation": "https://files.example.test/result.pdf",
    "fichierdecontenu_inf_fic_nom": "AMF/2025/07/result.pdf",
    "informationdeposee_inf_upg_inf_inf_upg_sts": "NEW",
    "informationdeposee_inf_upg_inf_inf_upg_rel": "previous-u-in",
}


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_info_financiere_searches_then_fetches_full_record_and_counts_skipped_types(tmp_path):
    requests = []
    unrelated = {
        **INDEX_RECORD,
        "recordid": "record-2",
        "informationdeposee_inf_tit_inf": "Voting rights",
        "subtype_of_information": "Voting rights",
        "uin_idt_uin": "123457_20250730",
    }

    def respond(request):
        requests.append(request)
        if request.url.params.get("select") == "*":
            return httpx.Response(200, json={"total_count": 1, "results": [INDEX_RECORD]})
        return httpx.Response(
            200,
            json={"total_count": 2, "results": [INDEX_RECORD, unrelated]},
        )

    client = _client(respond)
    with InfoFinanciereProvider(
        client=client,
        cache_path=None,
        ticker_by_isin={ISIN: "AI.PA"},
        minimum_interval_seconds=0,
    ) as provider:
        filings = provider.list_filings([ISIN], date(2025, 1, 1))

    assert len(filings) == 1
    filing = filings[0]
    assert filing.filing_id == "AMF:123456_20250730"
    assert filing.ticker == "AI.PA"
    assert filing.doc_type == "results_release"
    assert filing.reporting_period == "H1 2025"
    assert filing.status == "NEW"
    assert filing.predecessor_id == "previous-u-in"
    assert filing.license_attribution.filename == "AMF/2025/07/result.pdf"
    assert len(requests) == 2
    assert requests[0].url.host == "www.info-financiere.gouv.fr"
    assert requests[1].url.params.get("select") == "*"
    assert provider.skipped_type_counts == {"Ongoing regulated information / Voting rights": 1}


def test_info_financiere_bounded_search_uses_paris_day_and_filters_future_records():
    requests = []
    outside = {
        **INDEX_RECORD,
        "recordid": "future",
        "informationdeposee_inf_dat_emt": "2025-07-30T22:00:00+00:00",
    }

    def respond(request):
        requests.append(request)
        if request.url.params.get("select") == "*":
            return httpx.Response(200, json={"total_count": 1, "results": [INDEX_RECORD]})
        return httpx.Response(200, json={"total_count": 2, "results": [INDEX_RECORD, outside]})

    with InfoFinanciereProvider(
        client=_client(respond), cache_path=None, minimum_interval_seconds=0
    ) as provider:
        filings = provider.list_filings([ISIN], date(2025, 7, 30), until=date(2025, 7, 30))

    assert len(filings) == 1
    assert len(requests) == 2
    where = requests[0].url.params["where"]
    assert "2025-07-29T22:00:00+00:00" in where
    assert "2025-07-30T22:00:00+00:00" in where


def test_info_financiere_cache_uses_etag_and_accepts_not_modified(tmp_path):
    cache_path = tmp_path / "cache.json"
    requests = []
    response_body = {
        "total_count": 1,
        "results": [
            {
                **INDEX_RECORD,
                "informationdeposee_inf_tit_inf": "Annual financial report 2025",
                "subtype_of_information": "Annual financial report",
            }
        ],
    }

    def respond(request):
        requests.append(request)
        if request.headers.get("if-none-match") == '"sample-tag"':
            return httpx.Response(304, headers={"ETag": '"sample-tag"'})
        return httpx.Response(
            200,
            json=response_body,
            headers={"ETag": '"sample-tag"'},
        )

    with InfoFinanciereProvider(
        client=_client(respond),
        cache_path=cache_path,
        minimum_interval_seconds=0,
    ) as provider:
        first = provider.search_issuer_candidates(ISIN)
    with InfoFinanciereProvider(
        client=_client(respond),
        cache_path=cache_path,
        cache_fresh_seconds=0,
        minimum_interval_seconds=0,
    ) as provider:
        second = provider.search_issuer_candidates(ISIN)

    assert first[0].record_id == second[0].record_id == "record-1"
    assert requests[1].headers["if-none-match"] == '"sample-tag"'


def test_info_financiere_retries_server_errors(monkeypatch):
    attempts = []

    def respond(request):
        attempts.append(request)
        if len(attempts) == 1:
            return httpx.Response(503)
        return httpx.Response(
            200,
            json={"total_count": 0, "results": []},
        )

    monkeypatch.setattr("finagent.filings.info_financiere.time.sleep", lambda _: None)
    with InfoFinanciereProvider(
        client=_client(respond),
        cache_path=None,
        minimum_interval_seconds=0,
        retry_delay_seconds=0,
    ) as provider:
        assert provider.search_issuer_candidates(ISIN) == []

    assert len(attempts) == 2


def test_info_financiere_download_preserves_bytes_and_records_hash(tmp_path):
    content = b"%PDF-1.7\nsample"
    attachment_url = "https://files.example.test/result.pdf"

    def respond(request):
        assert request.url == httpx.URL(attachment_url)
        return httpx.Response(200, content=content, headers={"Content-Type": "application/pdf"})

    with InfoFinanciereProvider(
        client=_client(respond),
        raw_directory=tmp_path,
        cache_path=None,
        minimum_interval_seconds=0,
    ) as provider:
        result = provider.download(
            _sample_filing(attachment_url=attachment_url, filename="result.pdf")
        )

    assert result.raw_path is not None
    assert result.raw_path.read_bytes() == content
    assert result.raw_path.parts[-5:] == (
        "info_financiere",
        "AI.PA",
        "2025",
        "AMF_123456_20250730",
        "result.pdf",
    )
    assert result.content_hash == sha256(content).hexdigest()
    assert result.media_type == "application/pdf"


def test_info_financiere_download_reports_missing_attachment():
    def respond(request):
        return httpx.Response(404, request=request)

    filing = _sample_filing()
    with InfoFinanciereProvider(
        client=_client(respond),
        cache_path=None,
        minimum_interval_seconds=0,
    ) as provider:
        try:
            provider.download(filing)
        except MissingFilingAttachmentError as exc:
            assert exc.filing_id == filing.filing_id
            assert exc.url == filing.attachment_url
        else:
            raise AssertionError("Expected missing attachment error")


def test_document_type_filter_is_limited_to_requested_v1_types():
    assert (
        classify_document_type(
            "Document d'enregistrement universel 2025",
            "Periodic regulated information",
            "Universal registration document",
        )
        == "registration_document"
    )
    assert (
        classify_document_type(
            "Rapport financier semestriel 2025",
            "Periodic regulated information",
            "Half-year financial report",
        )
        == "half_year_report"
    )
    assert (
        classify_document_type(
            "Third Quarter 2026 Revenue",
            "Periodic regulated information",
            "Quarterly financial reporting",
        )
        == "results_release"
    )
    assert (
        classify_document_type(
            "Universal Annual Report 2025",
            "Periodic regulated information",
            "Annual financial report",
        )
        == "annual_report"
    )
    assert (
        classify_document_type(
            "Half-year report on the liquidity contract",
            "Ongoing regulated information",
            "Acquisition or disposal of the issuer's own shares",
        )
        is None
    )
    assert (
        classify_document_type(
            "Modalités de mise à disposition du Document d'Enregistrement Universel",
            "Periodic regulated information",
            "Annual financial and audit reports",
        )
        is None
    )
    assert classify_document_type("Voting rights", "Ongoing information", "Voting rights") is None


def test_quarterly_reporting_accepts_metadata_and_identifies_unambiguous_periods():
    assert (
        classify_document_type(
            "Q1 2026 Press Release - Solid activity",
            "Additional regulated information",
            "Quarterly financial reporting",
        )
        == "results_release"
    )
    assert quarterly_reporting_period("Q1 2026 Press Release") == (2026, 1)
    assert quarterly_reporting_period("T1 2026 Communique de presse") == (2026, 1)
    assert quarterly_reporting_period("What were the third quarter 2026 results?") == (2026, 3)
    assert quarterly_reporting_period("Q1 2026 compared with Q1 2025") is None


def test_reconciliation_exact_name_mismatch_and_ir_only_cases():
    matching_stock = Stock(
        ticker="AI.PA",
        name="Air Liquide",
        isin=ISIN,
        sector="Industrials",
    )
    mismatch_stock = Stock(
        ticker="ONE.PA",
        name="Example Company",
        isin="FR0000000001",
        sector="Industrials",
    )
    airbus_stock = Stock(
        ticker="AIR.PA",
        name="Airbus",
        isin="NL0000235190",
        sector="Industrials",
    )

    class FakeProvider:
        def search_issuer_candidates(self, isin):
            names = {
                ISIN: "L'AIR LIQUIDE SA",
                mismatch_stock.isin: "Different Issuer",
                airbus_stock.isin: "EADS",
            }
            if isin not in names:
                return []
            return [
                FilingIndexCandidate(
                    record_id=f"record-{isin}",
                    isin=isin,
                    issuer_name=names[isin],
                    published_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]

    provider = FakeProvider()
    assert reconcile_company(matching_stock, provider).coverage == "amf_verified"
    assert reconcile_company(mismatch_stock, provider).coverage == "amf_unverified"
    ir_only = reconcile_company(airbus_stock, provider)
    assert ir_only.coverage == "ir_only"
    assert "EADS" in ir_only.note
    assert normalize_company_name("CREDIT AGRICOLE S.A.") == normalize_company_name(
        "Credit Agricole"
    )


def test_reconciliation_does_not_verify_from_a_stale_issuer_name():
    stock = Stock(
        ticker="ONE.PA",
        name="Example Company",
        isin="FR0000000001",
        sector="Industrials",
    )

    class FakeProvider:
        def search_issuer_candidates(self, isin):
            return [
                FilingIndexCandidate(
                    record_id="old",
                    isin=isin,
                    issuer_name="Example Company",
                    published_at=datetime(2024, 1, 1, tzinfo=UTC),
                ),
                FilingIndexCandidate(
                    record_id="new",
                    isin=isin,
                    issuer_name="Different Current Issuer",
                    published_at=datetime(2025, 1, 1, tzinfo=UTC),
                ),
            ]

    result = reconcile_company(stock, FakeProvider())
    assert result.coverage == "amf_unverified"


def test_reconcile_universe_persists_statuses_and_nonverified_candidates(tmp_path):
    rows = [
        {
            "ticker": f"TEST{index}.PA",
            "name": f"Company {index}",
            "isin": f"FR{index:010d}",
            "sector": "Industrials",
            "aliases": "",
        }
        for index in range(40)
    ]
    rows[0]["name"] = "Example Company"
    rows[0]["isin"] = "FR0000120073"
    rows[1]["ticker"] = "STLAP.PA"
    rows[1]["name"] = "Stellantis"
    rows[1]["isin"] = "NL00150001Q9"
    rows[2]["name"] = "Manual Candidate"
    rows[2]["isin"] = "FR0000000002"
    universe_path = tmp_path / "cac40.csv"
    review_path = tmp_path / "filings_reconciliation_review.csv"
    with universe_path.open("w", encoding="utf-8", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    class FakeProvider:
        def search_issuer_candidates(self, isin):
            if isin == "FR0000120073":
                name = "EXAMPLE COMPANY SE"
            elif isin == "NL00150001Q9":
                name = "STELLANTIS NV"
            elif isin == "FR0000000002":
                name = "DIFFERENT LEGAL ISSUER"
            else:
                return []
            return [
                FilingIndexCandidate(
                    record_id=f"record-{isin}",
                    isin=isin,
                    issuer_name=name,
                    published_at=datetime(2025, 1, 1, tzinfo=UTC),
                )
            ]

    results = reconcile_universe(
        load_universe(universe_path),
        FakeProvider(),
        universe_path,
        review_path,
        approved_isins={"FR0000000002"},
    )

    persisted = load_universe(universe_path)
    assert persisted[0].filings_coverage == "amf_verified"
    assert persisted[0].amf_issuer_name == "EXAMPLE COMPANY SE"
    assert persisted[1].filings_coverage == "ir_only"
    assert persisted[2].filings_coverage == "amf_verified"
    assert persisted[2].reconciliation_note.startswith("User-approved exact ISIN")
    review_text = review_path.read_text(encoding="utf-8")
    assert "STLAP.PA" in review_text
    assert "STELLANTIS NV" in review_text
    assert sum(result.coverage != "amf_verified" for result in results) == 38

    reconcile_universe(
        persisted,
        FakeProvider(),
        universe_path,
        review_path,
    )
    assert load_universe(universe_path)[2].filings_coverage == "amf_verified"


def test_extract_pdf_pages_and_chunk_metadata(tmp_path):
    pdf_path = tmp_path / "sample.pdf"
    document = pymupdf.open()
    first_page = document.new_page()
    first_page.insert_text(
        (72, 72),
        "Quarterly results\nRevenue increased significantly this period.\nPAGE 1/2",
    )
    document.new_page()
    document.save(pdf_path)
    document.close()

    pages = extract_pdf_pages(pdf_path)
    filing = _sample_filing(
        raw_path=pdf_path,
        content_hash=sha256(pdf_path.read_bytes()).hexdigest(),
    )
    chunks = chunk_filing_pages(filing, pages, max_characters=35)

    assert [page.page_number for page in pages] == [1, 2]
    assert pages[0].page_label == "PAGE 1/2"
    assert pages[0].extractor == "PyMuPDF"
    assert pages[1].extraction_status == "low_text"
    assert chunks
    assert all(chunk.page_number in {1, 2} for chunk in chunks)
    assert all(len(chunk.text) <= 35 for chunk in chunks)
    assert chunks[0].ticker == "AI.PA"
    assert chunks[0].source_url == filing.attachment_url


def test_chunk_filing_pages_adds_structured_table_chunks(tmp_path):
    pdf_path = tmp_path / "table.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 60), "FINANCIAL RESULTS")
        for x in (50, 180, 280):
            page.draw_line((x, 80), (x, 170))
        for y in (80, 110, 140, 170):
            page.draw_line((50, y), (280, y))
        for x, y, text in (
            (60, 100, "Metric"),
            (190, 100, "2025"),
            (60, 130, "Revenue"),
            (190, 130, "100"),
        ):
            page.insert_text((x, y), text)
        document.save(pdf_path)

    pages = extract_pdf_pages(pdf_path)
    filing = _sample_filing(
        raw_path=pdf_path,
        content_hash=sha256(pdf_path.read_bytes()).hexdigest(),
    )
    chunks = chunk_filing_pages(filing, pages)

    table_chunks = [chunk for chunk in chunks if chunk.structured_text]
    assert table_chunks
    assert table_chunks[0].section_title == "FINANCIAL RESULTS"
    assert "Period:" in table_chunks[0].text
    assert "Revenue" in table_chunks[0].text
    assert "100" in table_chunks[0].text
    assert table_chunks[0].table_title


def test_inspect_pdf_page_preserves_text_table_cells_and_page_number(tmp_path):
    pdf_path = tmp_path / "table.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        for x in (50, 180, 280):
            page.draw_line((x, 80), (x, 170))
        for y in (80, 110, 140, 170):
            page.draw_line((50, y), (280, y))
        for x, y, text in (
            (60, 100, "Metric"),
            (190, 100, "2025"),
            (60, 130, "Revenue"),
            (190, 130, "100"),
            (60, 160, "Profit"),
            (190, 160, "20"),
        ):
            page.insert_text((x, y), text)
        document.new_page()
        document.save(pdf_path)

    inspection = inspect_pdf_page(pdf_path, 1)

    assert inspection.page.page_number == 1
    assert "Revenue" in inspection.page.text
    assert len(inspection.tables) == 1
    assert inspection.tables[0].rows == [
        ["Metric", "2025"],
        ["Revenue", "100"],
        ["Profit", "20"],
    ]
    assert inspect_pdf_page(pdf_path, 2).page.extraction_status == "low_text"
    assert inspect_pdf_page(pdf_path, 2).tables == []
    with pytest.raises(ValueError, match="exceeds"):
        inspect_pdf_page(pdf_path, 3)
    with pytest.raises(ValueError, match="start at 1"):
        inspect_pdf_page(pdf_path, 0)


def test_inspect_pdf_page_preserves_empty_table_headers(tmp_path, monkeypatch):
    from types import SimpleNamespace

    pdf_path = tmp_path / "table.pdf"
    with pymupdf.open() as document:
        document.new_page()
        document.save(pdf_path)
    table = SimpleNamespace(
        bbox=(0, 0, 10, 10),
        header=SimpleNamespace(names=["Metric", None], external=False),
        extract=lambda: [["Revenue", "100"]],
    )
    monkeypatch.setattr(pymupdf.Page, "find_tables", lambda page: SimpleNamespace(tables=[table]))
    result = inspect_pdf_page(pdf_path, 1)
    assert result.tables[0].header == ["Metric", None]


def test_inspect_pdf_page_reports_table_detector_failure(tmp_path, monkeypatch):
    pdf_path = tmp_path / "table.pdf"
    with pymupdf.open() as document:
        document.new_page()
        document.save(pdf_path)
    monkeypatch.setattr(pymupdf.Page, "find_tables", lambda page: None)
    with pytest.raises(RuntimeError, match="Table detection failed on page 1"):
        inspect_pdf_page(pdf_path, 1)


def _sample_filing(
    *,
    attachment_url: str = "https://files.example.test/report.pdf",
    filename: str = "AMF/2025/07/report.pdf",
    raw_path=None,
    content_hash: str | None = None,
):
    from finagent.filings.models import Filing, LicenseAttribution

    return Filing(
        filing_id="AMF:123456_20250730",
        record_id="record-1",
        dissemination_code="AMF",
        uin="123456_20250730",
        issuer_name="Air Liquide",
        isin=ISIN,
        ticker="AI.PA",
        doc_type="results_release",
        subtype="Inside Information",
        title="Air Liquide H1 2025 results",
        reporting_period="H1 2025",
        published_at=datetime(2025, 7, 30, tzinfo=UTC),
        fetched_at=datetime(2025, 7, 31, tzinfo=UTC),
        metadata_url=f"{API_URL}?recordid=record-1",
        attachment_url=attachment_url,
        attachment_filename=filename,
        raw_path=raw_path,
        content_hash=content_hash,
        license_attribution=LicenseAttribution(
            dataset="AMF test dataset",
            download_url=attachment_url,
            filename=filename,
            file_date=date(2025, 7, 30),
        ),
    )
