import pandas as pd
from fastapi.testclient import TestClient

from finagent.api.app import create_app
from finagent.api.service import RetrievalService


def _fixture_service(tmp_path):
    chunks = pd.DataFrame(
        [
            {
                "chunk_id": "chunk:a",
                "parent_chunk_ids": '["MC.PA:filing-a#p3"]',
                "source_type": "filing",
                "ticker": "MC.PA",
                "isin": "FR0000121014",
                "doc_type": "results_release",
                "published_at": pd.Timestamp("2026-05-01T22:30:00Z"),
                "reporting_period": "FY2025",
                "language": "fr",
                "page_number": 3,
                "page_label": None,
                "source_url": "https://example.test/report.pdf",
                "source_locator": "MC.PA:filing-a#p3",
                "attachment_hash": "hash-a",
                "chunk_content_hash": "text-hash",
                "chunker_version": "passage-v1",
                "text": "LVMH chiffre d'affaires 2025.",
                "low_text": False,
                "is_boilerplate_candidate": False,
            },
            {
                "chunk_id": "chunk:b",
                "parent_chunk_ids": '["MC.PA:filing-b#p3"]',
                "source_type": "filing",
                "ticker": "MC.PA",
                "isin": "FR0000121014",
                "doc_type": "results_release",
                "published_at": pd.Timestamp("2026-05-01T22:30:00Z"),
                "reporting_period": "FY2025",
                "language": "fr",
                "page_number": 3,
                "page_label": None,
                "source_url": "https://example.test/report-copy.pdf",
                "source_locator": "MC.PA:filing-b#p3",
                "attachment_hash": "hash-b",
                "chunk_content_hash": "text-hash",
                "chunker_version": "passage-v1",
                "text": "LVMH chiffre d'affaires 2025.",
                "low_text": False,
                "is_boilerplate_candidate": False,
            },
        ]
    )
    sources = pd.DataFrame(
        [
            {
                "chunk_id": "chunk:a",
                "source_record_id": "MC.PA:filing-a",
                "ticker": "MC.PA",
                "isin": "FR0000121014",
                "doc_type": "results_release",
                "published_at": pd.Timestamp("2026-05-01T22:30:00Z"),
                "source_url": "https://example.test/report.pdf",
                "source_locator": "MC.PA:filing-a#p3",
            },
            {
                "chunk_id": "chunk:b",
                "source_record_id": "MC.PA:filing-b",
                "ticker": "MC.PA",
                "isin": "FR0000121014",
                "doc_type": "results_release",
                "published_at": pd.Timestamp("2026-05-01T22:30:00Z"),
                "source_url": "https://example.test/report-copy.pdf",
                "source_locator": "MC.PA:filing-b#p3",
            },
        ]
    )
    filings = pd.DataFrame(
        [
            {
                "filing_id": "MC.PA:filing-a",
                "title": "LVMH Q1 results",
                "attachment_url": "https://example.test/report.pdf",
            },
            {
                "filing_id": "MC.PA:filing-b",
                "title": "Duplicate LVMH release",
                "attachment_url": "https://example.test/report-copy.pdf",
            },
        ]
    )
    tmp_path.mkdir(parents=True, exist_ok=True)
    sources_path = tmp_path / "chunk_sources.parquet"
    filings_path = tmp_path / "filings.parquet"
    sources.to_parquet(sources_path, index=False)
    filings.to_parquet(filings_path, index=False)
    service = RetrievalService(
        root=tmp_path,
        chunks=chunks,
        embeddings=pd.DataFrame(columns=["model_id", "chunk_content_hash", "dimensions", "vector"]),
    )
    service.sources = sources
    service.filings = filings
    return service


def test_search_requires_ticker(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    response = client.get("/search", params={"q": "chiffre d'affaires"})

    assert response.status_code == 422


def test_tickers_cors_allows_only_the_frontend_origin(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    allowed = client.get("/tickers", headers={"Origin": "http://localhost:5173"})
    disallowed = client.get("/tickers", headers={"Origin": "http://127.0.0.1:5173"})

    assert allowed.status_code == 200
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert "access-control-allow-origin" not in disallowed.headers


def test_bm25_filters_duplicate_aliases_and_pdf_anchor(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    response = client.get(
        "/search",
        params={
            "q": "chiffre d'affaires",
            "ticker": "MC.PA",
            "doc_type": "results_release",
            "mode": "bm25",
            "k": 5,
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload["results"]) == 1
    result = payload["results"][0]
    assert result["source_link"] == "https://example.test/report.pdf#page=3"
    assert result["also_in"]
    assert {alias["filing_id"] for alias in result["also_in"]} == {"MC.PA:filing-b"}


def test_dense_missing_key_falls_back_to_bm25(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    response = client.get(
        "/search",
        params={"q": "revenus", "ticker": "MC.PA", "mode": "dense"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["mode"] == "bm25"
    assert payload["requested_mode"] == "dense"
    assert payload["warnings"]
    assert "OPENAI_API_KEY" in payload["warnings"][0]


def test_chunk_detail_returns_full_text_and_aliases(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    detail_response = client.get("/chunks/MC.PA:filing-a%23p3")

    assert detail_response.status_code == 200
    detail = detail_response.json()
    assert detail["text"] == "LVMH chiffre d'affaires 2025."
    assert detail["source_link"].endswith("#page=3")
    assert detail["also_in"]


def test_chunk_detail_accepts_representative_chunk_id(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    detail_response = client.get("/chunks/chunk:a")

    assert detail_response.status_code == 200
    assert detail_response.json()["text"] == "LVMH chiffre d'affaires 2025."


def test_chunk_detail_not_found(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    response = client.get("/chunks/unknown")

    assert response.status_code == 404
