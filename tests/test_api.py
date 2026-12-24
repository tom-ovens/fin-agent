import hashlib
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime

import httpx
import pandas as pd
import pymupdf
import pytest
from fastapi.testclient import TestClient

from finagent.api.app import create_app
from finagent.api.eval_models import EvaluationResult, QuestionSummary, VariantResult
from finagent.api.pooled import Pool, PoolCandidate, Rank, _score
from finagent.api.service import RetrievalService
from finagent.assistant import GeneratedAnswer, Statement, TokenUsage
from finagent.brief_refresh import BriefRefresher
from finagent.filings.models import Filing, LicenseAttribution
from finagent.market.yahoo import OUTPUT_COLUMNS
from finagent.news.base import NewsItem
from finagent.news.storage import upsert_news
from finagent.retrieval.embeddings import SMALL_MODEL, EmbeddingCache, OpenAIEmbeddingProvider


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


class _NoQuestionRefresh:
    def refresh_question_filings(
        self,
        retrieval,
        ticker,
        since,
        target,
        *,
        quarter,
        max_attachments=100,
    ):
        return retrieval, []


def test_search_requires_ticker(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    response = client.get("/search", params={"q": "chiffre d'affaires"})

    assert response.status_code == 422


def test_search_alias_is_not_visible_before_its_publication_date(tmp_path):
    service = _fixture_service(tmp_path)
    alias = service.sources.iloc[[0]].copy()
    alias["ticker"] = "AI.PA"
    alias["published_at"] = pd.Timestamp("2026-05-04T10:00:00Z")
    service.sources = pd.concat([service.sources, alias], ignore_index=True)
    client = TestClient(create_app(root=tmp_path, service=service))
    early = client.get(
        "/search", params={"q": "LVMH", "ticker": "AI.PA", "as_of": "2026-05-03", "mode": "bm25"}
    ).json()
    later = client.get(
        "/search", params={"q": "LVMH", "ticker": "AI.PA", "as_of": "2026-05-04", "mode": "bm25"}
    ).json()
    assert not early["results"]
    assert later["results"]


def test_assistant_local_evidence_date_filter_and_price_history(tmp_path):
    service = _fixture_service(tmp_path)
    news = service.chunks.iloc[0].copy()
    news["chunk_id"] = "chunk:news"
    news["chunk_content_hash"] = "news-hash"
    news["parent_chunk_ids"] = '["news:fixture:0"]'
    news["source_type"] = "news"
    news["text"] = "chiffre affaires news fixture"
    service.chunks = pd.concat([service.chunks, news.to_frame().T], ignore_index=True)
    prices_path = tmp_path / "data" / "parquet" / "prices.parquet"
    prices_path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {"ticker": "MC.PA", "date": "2026-04-30", "close": 100.0},
            {"ticker": "MC.PA", "date": "2026-05-01", "close": 110.0},
            {"ticker": "MC.PA", "date": "2026-05-02", "close": 200.0},
        ]
    ).to_parquet(prices_path)
    app = create_app(root=tmp_path, service=service)
    app.state.question_refresher = _NoQuestionRefresh()
    client = TestClient(app)
    payload = {"ticker": "MC.PA", "question": "chiffre affaires", "as_of": "2026-05-01"}
    early = client.post("/assistant/answer", json=payload)
    assert early.status_code == 200
    data = early.json()
    assert data["status"] == "evidence_only"
    assert [item["kind"] for item in data["evidence"]] == ["price"]
    assert "110.0000" in data["evidence"][0]["text"]
    assert "10.00%" in data["evidence"][0]["text"]
    assert "200.0000" not in data["evidence"][0]["text"]
    assert "110.0000 EUR" in data["evidence"][0]["text"]
    payload["as_of"] = "2026-05-02"
    later = client.post("/assistant/answer", json=payload).json()
    assert any(item["kind"] == "filing" for item in later["evidence"])
    assert any(item["kind"] == "news" for item in later["evidence"])
    assert "MC.PA" in {item["ticker"] for item in client.get("/assistant/tickers").json()}
    assert (
        client.post("/assistant/answer", json={**payload, "ticker": "INVALID"}).status_code == 422
    )


def test_company_question_cites_matching_quarter_alias(tmp_path):
    service = _fixture_service(tmp_path)
    service.chunks.loc[0, "published_at"] = pd.Timestamp("2026-05-04T10:00:00Z")
    service.filings["ticker"] = "MC.PA"
    service.filings.loc[0, "title"] = "2025 annual report"
    service.filings = pd.concat(
        [
            service.filings,
            pd.DataFrame(
                [{"filing_id": "MC.PA:q1", "ticker": "MC.PA", "title": "Q1 2026 results"}]
            ),
        ],
        ignore_index=True,
    )
    alias = service.sources.iloc[[0]].copy()
    alias["source_record_id"] = "MC.PA:q1"
    alias["published_at"] = pd.Timestamp("2026-05-01T10:00:00Z")
    alias["source_url"] = "https://example.test/q1.pdf"
    alias["source_locator"] = "MC.PA:q1#p3"
    service.sources = pd.concat([service.sources, alias], ignore_index=True)
    app = create_app(root=tmp_path, service=service)
    app.state.question_refresher = _NoQuestionRefresh()
    client = TestClient(app)
    early = client.post(
        "/assistant/answer",
        json={"ticker": "MC.PA", "question": "LVMH chiffre Q1 2026", "as_of": "2026-04-30"},
    ).json()
    assert early["status"] == "insufficient_evidence"
    result = client.post(
        "/assistant/answer",
        json={"ticker": "MC.PA", "question": "LVMH chiffre Q1 2026", "as_of": "2026-05-02"},
    ).json()
    assert result["evidence"][0]["title"] == "Q1 2026 results"
    assert result["evidence"][0]["published_at"].startswith("2026-05-01")
    assert result["evidence"][0]["source_link"] == "https://example.test/q1.pdf#page=3"


def test_assistant_generation_checks_citations_and_does_not_call_on_missing_evidence(tmp_path):
    service = _fixture_service(tmp_path)
    app = create_app(root=tmp_path, service=service)
    app.state.question_refresher = _NoQuestionRefresh()

    class FakeProvider:
        def __init__(self):
            self.calls = 0
            self.citations = ["S1"]

        def generate(self, question, evidence):
            self.calls += 1
            assert question.startswith("As of 2026-05-02:")
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[Statement(text="Supported statement", source_ids=self.citations)],
                ),
                "fixture-model",
                TokenUsage(input_tokens=42, output_tokens=7),
                None,
            )

    provider = FakeProvider()
    app.state.answer_provider = provider
    client = TestClient(app)
    payload = {
        "ticker": "MC.PA",
        "question": "chiffre affaires",
        "as_of": "2026-05-02",
        "generate": True,
    }
    response = client.post("/assistant/answer", json=payload)
    assert response.status_code == 200
    assert response.json()["statements"][0]["source_ids"] == ["S1"]
    assert response.json()["usage"]["input_tokens"] == 42
    provider.citations = ["S99"]
    assert client.post("/assistant/answer", json=payload).status_code == 502
    no_evidence = client.post("/assistant/answer", json={**payload, "as_of": "2020-01-01"})
    assert no_evidence.json()["status"] == "insufficient_evidence"
    assert provider.calls == 2


def test_company_question_fetches_missing_quarterly_filing_and_reuses_it(tmp_path, monkeypatch):
    service = _fixture_service(tmp_path)
    stock = service.stocks["AC.PA"]
    old_chunk = service.chunks.iloc[0].copy()
    old_chunk["chunk_id"] = "chunk:old-accor"
    old_chunk["parent_chunk_ids"] = '["AC:old#p1"]'
    old_chunk["ticker"] = stock.ticker
    old_chunk["published_at"] = pd.Timestamp("2025-04-23T16:00:00Z")
    old_chunk["source_locator"] = "AC:old#p1"
    old_chunk["text"] = "Accor Q1 results for 2025."
    service.chunks = pd.concat([service.chunks, old_chunk.to_frame().T], ignore_index=True)
    old_source = service.sources.iloc[0].copy()
    old_source["chunk_id"] = old_chunk["chunk_id"]
    old_source["source_record_id"] = "AC:old"
    old_source["ticker"] = stock.ticker
    old_source["published_at"] = old_chunk["published_at"]
    service.sources = pd.concat([service.sources, old_source.to_frame().T], ignore_index=True)
    service.filings = pd.concat(
        [
            service.filings,
            pd.DataFrame(
                [{"filing_id": "AC:old", "ticker": stock.ticker, "title": "Q1 2025 Results"}]
            ),
        ],
        ignore_index=True,
    )
    pdf = tmp_path / "fixture.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text(
            (72, 72),
            "Accor Q1 2026 results. Fixture revenue was 100 million euros for the quarter.",
        )
        document.save(pdf)
    content_hash = hashlib.sha256(pdf.read_bytes()).hexdigest()

    def filing(identifier, title, published):
        return Filing(
            filing_id=f"AMF:{identifier}",
            record_id=identifier,
            dissemination_code="AMF",
            uin=identifier,
            issuer_name=stock.name,
            isin=stock.isin,
            ticker=stock.ticker,
            doc_type="results_release",
            title=title,
            reporting_period="Q1 2026",
            published_at=published,
            fetched_at=datetime(2026, 5, 2, tzinfo=UTC),
            metadata_url="https://example.test/metadata",
            attachment_url="https://example.test/filing.pdf",
            attachment_filename="filing.pdf",
            raw_path=pdf,
            content_hash=content_hash,
            license_attribution=LicenseAttribution(
                dataset="fixture",
                download_url="https://example.test/filing.pdf",
                filename="filing.pdf",
                file_date=published.date(),
            ),
        )

    filings = [
        filing("q1", "Q1 2026 Press Release", datetime(2026, 4, 23, 16, tzinfo=UTC)),
        filing("q3", "Q3 2026 Press Release", datetime(2026, 4, 24, 16, tzinfo=UTC)),
    ]
    searches = []
    downloads = []

    class FakeFilings:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_filings(self, isins, since, *, until):
            searches.append((isins, since, until))
            return [item for item in filings if since <= item.published_at.date() <= until]

        def download(self, item):
            downloads.append(item.filing_id)
            return item

    monkeypatch.setattr("finagent.brief_sources.InfoFinanciereProvider", FakeFilings)
    app = create_app(root=tmp_path, service=service)
    client = TestClient(app)
    payload = {
        "ticker": "AC.PA",
        "question": "What were the Q1 2026 results?",
        "as_of": "2026-04-01",
    }
    before_period = client.post("/assistant/answer", json={**payload, "as_of": "2025-12-31"}).json()
    assert before_period["status"] == "insufficient_evidence"
    assert searches == [([stock.isin], date(2023, 1, 1), date(2025, 12, 31))]
    early = client.post("/assistant/answer", json=payload).json()
    assert early["status"] == "insufficient_evidence"
    assert not downloads
    result = client.post("/assistant/answer", json={**payload, "as_of": "2026-05-02"}).json()
    assert result["status"] == "evidence_only"
    assert set(downloads) == {"AMF:q1", "AMF:q3"}
    assert len(result["evidence"]) >= 1
    q1 = next(item for item in result["evidence"] if item["title"] == "Q1 2026 Press Release")
    assert q1["company_name"] == "Accor"
    assert "100 million" in q1["text"]
    assert searches[-1] == ([stock.isin], date(2023, 1, 1), date(2026, 5, 2))
    repeated = client.post("/assistant/answer", json={**payload, "as_of": "2026-05-02"}).json()
    assert repeated["evidence"] == result["evidence"]
    assert len(searches) == 4
    assert set(downloads) == {"AMF:q1", "AMF:q3"}
    assert app.state.evaluation_service.retrieval is app.state.retrieval_service
    assert app.state.pool_service.retrieval is app.state.retrieval_service

    class AnswerProvider:
        def generate(self, question, evidence):
            assert "Accor (AC.PA)" in question
            q1 = next(item for item in evidence if item.title == "Q1 2026 Press Release")
            assert q1.title == "Q1 2026 Press Release"
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[Statement(text="Fixture results.", source_ids=[evidence[0].id])],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                None,
            )

    app.state.answer_provider = AnswerProvider()
    answer = client.post(
        "/assistant/answer", json={**payload, "as_of": "2026-05-02", "generate": True}
    ).json()
    assert answer["status"] == "generated"
    assert answer["statements"][0]["source_ids"] == [answer["evidence"][0]["id"]]
    assert len(searches) == 5


@pytest.mark.parametrize(
    ("question",),
    [
        ("What were Q1 2026 results?",),
        ("What were the results?",),
    ],
)
def test_company_question_reports_official_filing_refresh_failure(tmp_path, monkeypatch, question):
    searches = []

    class FailedFilings:
        def __init__(self, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def list_filings(self, isins, since, *, until):
            searches.append((since, until))
            raise OSError("fixture AMF unavailable")

    monkeypatch.setattr("finagent.brief_sources.InfoFinanciereProvider", FailedFilings)
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    result = (
        TestClient(app)
        .post(
            "/assistant/answer",
            json={
                "ticker": "AC.PA",
                "question": question,
                "as_of": "2026-05-02",
                "generate": True,
            },
        )
        .json()
    )
    assert result["status"] == "insufficient_evidence"
    assert any("fixture AMF unavailable" in warning for warning in result["warnings"])
    assert result["provider_exchange"] is None
    assert searches == [(date(2023, 1, 1), date(2026, 5, 2))]


def test_daily_brief_uses_only_target_date_and_surfaces_missing_data(tmp_path):
    service = _fixture_service(tmp_path)
    prices_path = tmp_path / "data" / "parquet" / "prices.parquet"
    prices_path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {"ticker": ticker, "date": day, "close": close}
            for ticker, day, close in [
                ("MC.PA", "2026-05-01", 100.0),
                ("MC.PA", "2026-05-02", 110.0),
                ("MC.PA", "2026-05-03", 200.0),
                ("AI.PA", "2026-05-01", 100.0),
                ("AI.PA", "2026-05-02", 95.0),
            ]
        ]
    ).to_parquet(prices_path)

    class EmptyProvider:
        def fetch_prices(self, tickers, start, end=None):
            return pd.DataFrame(columns=OUTPUT_COLUMNS)

    class NoSources:
        def refresh(self, retrieval, tickers, target):
            return retrieval, []

    class FakeGeneration:
        def __init__(self):
            self.calls = 0

        def generate(self, question, evidence):
            self.calls += 1
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[Statement(text="Fixture summary", source_ids=[evidence[0].id])],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                None,
            )

    app = create_app(root=tmp_path, service=service)
    app.state.brief_refresher = BriefRefresher(EmptyProvider(), NoSources())
    provider = FakeGeneration()
    app.state.answer_provider = provider
    client = TestClient(app)
    assert client.post("/assistant/brief", json={"date": "2026-05-02"}).status_code == 422
    assert (
        client.post("/assistant/brief", json={"date": "2026-05-02", "generate": False}).status_code
        == 422
    )
    response = client.post("/assistant/brief", json={"date": "2026-05-02", "generate": True}).json()
    assert response["status"] == "generated"
    assert [item["ticker"] for item in response["evidence"] if item["kind"] == "price"] == [
        "MC.PA",
        "AI.PA",
    ]
    assert "200.0000" not in json.dumps(response)
    assert any("do not establish the cause" in warning for warning in response["warnings"])
    fallback = client.post("/assistant/brief", json={"date": "2026-05-04", "generate": True}).json()
    assert fallback["effective_date"] == "2026-05-03"
    assert fallback["requested_date"] == "2026-05-04"
    missing = client.post("/assistant/brief", json={"date": "2026-04-29", "generate": True})
    assert missing.json()["status"] == "insufficient_evidence"
    assert missing.json()["provider_exchange"] is None
    assert provider.calls == 2


@pytest.mark.parametrize("insufficient", [False, True])
def test_daily_brief_returns_actual_openai_bodies_and_all_evidence(
    tmp_path, monkeypatch, insufficient
):
    service = _fixture_service(tmp_path)
    prices_path = tmp_path / "data" / "parquet" / "prices.parquet"
    prices_path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {"ticker": "MC.PA", "date": "2026-05-01", "close": 100.0},
            {"ticker": "MC.PA", "date": "2026-05-02", "close": 110.0},
        ]
    ).to_parquet(prices_path)
    app = create_app(root=tmp_path, service=service)

    class Refresher:
        def prepare(self, retrieval, target):
            return target, retrieval, []

    app.state.brief_refresher = Refresher()
    client = TestClient(app)
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-secret")
    sent = []
    response_body = json.dumps(
        {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {
                                "insufficient_evidence": insufficient,
                                "statements": []
                                if insufficient
                                else [{"text": "Fixture summary.", "source_ids": ["S1"]}],
                            }
                        )
                    },
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
        indent=2,
    )

    def handler(request):
        sent.append(request)
        return httpx.Response(200, text=response_body)

    http_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: http_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    response = client.post("/assistant/brief", json={"date": "2026-05-02", "generate": True})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == ("insufficient_evidence" if insufficient else "generated")
    exchange = result["provider_exchange"]
    assert exchange["request_body"].encode("utf-8") == sent[0].content
    assert exchange["response_body"] == response_body
    assert "fixture-secret" not in json.dumps(result)
    context = json.loads(json.loads(exchange["request_body"])["messages"][1]["content"])
    assert [item["id"] for item in context["evidence"]] == [
        item["id"] for item in result["evidence"]
    ]


def test_daily_brief_publishes_refreshed_search_service(tmp_path):
    original = _fixture_service(tmp_path)
    updated = _fixture_service(tmp_path)

    class Refresher:
        def prepare(self, retrieval, requested):
            assert retrieval is original
            return None, updated, ["Price data unavailable."]

    app = create_app(root=tmp_path, service=original)
    app.state.brief_refresher = Refresher()
    result = (
        TestClient(app)
        .post("/assistant/brief", json={"date": "2026-05-04", "generate": True})
        .json()
    )
    assert result["status"] == "insufficient_evidence"
    assert "Price data unavailable." in result["warnings"]
    assert app.state.retrieval_service is updated
    assert app.state.evaluation_service.retrieval is updated
    assert app.state.pool_service.retrieval is updated


def test_daily_brief_includes_company_names_and_recent_market_news(tmp_path):
    service = _fixture_service(tmp_path)
    path = tmp_path / "data" / "parquet" / "prices.parquet"
    path.parent.mkdir(parents=True)
    pd.DataFrame(
        [
            {"ticker": ticker, "date": day, "close": close}
            for ticker, day, close in [
                ("MC.PA", "2026-05-01", 100),
                ("MC.PA", "2026-05-02", 110),
                ("AI.PA", "2026-05-01", 100),
                ("AI.PA", "2026-05-02", 95),
            ]
        ]
    ).to_parquet(path)
    news = [
        NewsItem(
            uuid=identifier,
            title=title,
            description="A public summary.",
            url=f"https://example.test/{identifier}",
            source="Fixture",
            language="en",
            published_at=datetime.fromisoformat(timestamp),
            date_estimated=identifier == "recent",
            tickers=["SAN.PA"],
        )
        for identifier, title, timestamp in [
            ("recent", "Sanofi reports results", "2026-05-02T18:00:00+00:00"),
            ("future", "Later story", "2026-05-02T22:30:00+00:00"),
            ("old", "Old story", "2026-04-25T18:00:00+00:00"),
        ]
    ]
    upsert_news(news, tmp_path / "data" / "parquet" / "news.parquet")

    class NoPrices:
        def fetch_prices(self, tickers, start, end=None):
            return pd.DataFrame(columns=OUTPUT_COLUMNS)

    class NoSources:
        def refresh(self, retrieval, tickers, target):
            return retrieval, []

    class CapturingProvider:
        def __init__(self):
            self.news_calls = 0

        def generate(self, question, evidence):
            if evidence[0].kind != "news":
                self.question = question
                self.evidence = evidence
            else:
                self.news_calls += 1
                if self.news_calls == 1:
                    return (
                        GeneratedAnswer(insufficient_evidence=True, statements=[]),
                        "fixture",
                        TokenUsage(input_tokens=10, output_tokens=5),
                        None,
                    )
            return (
                GeneratedAnswer(
                    insufficient_evidence=False,
                    statements=[
                        Statement(text="Fixture summary.", source_ids=[item.id])
                        for item in (evidence if evidence[0].kind == "news" else evidence[:1])
                    ],
                ),
                "fixture",
                TokenUsage(input_tokens=10, output_tokens=5),
                None,
            )

    app = create_app(root=tmp_path, service=service)
    app.state.brief_refresher = BriefRefresher(NoPrices(), NoSources())
    provider = CapturingProvider()
    app.state.answer_provider = provider
    client = TestClient(app)
    payload = {"date": "2026-05-02", "generate": True}
    response = client.post("/assistant/brief", json=payload).json()
    assert response["status"] == "generated"
    assert provider.news_calls == 2
    assert response["news_unsummarized_ids"] == []
    assert response["usage"] == {"input_tokens": 30, "output_tokens": 15}
    movers = response["brief"]["movers"]
    assert [item["company_name"] for item in movers] == [
        service.stocks["MC.PA"].name,
        service.stocks["AI.PA"].name,
    ]
    assert [round(item["change_percent"]) for item in movers] == [10, -5]
    evidence = {item["id"]: item for item in response["evidence"]}
    headlines = [evidence[id]["title"] for id in response["brief"]["market_news_ids"]]
    assert headlines == ["Sanofi reports results"]
    assert evidence[response["brief"]["market_news_ids"][0]]["date_estimated"]
    assert evidence[movers[0]["price_evidence_id"]]["kind"] == "price"
    assert any("automatic rules" in warning for warning in response["warnings"])

    generated = client.post("/assistant/brief", json={**payload, "generate": True}).json()
    assert generated["status"] == "generated"
    assert "Do not infer causation" in provider.question
    assert "human-readable daily market summary" in provider.question
    assert "connected prose" in provider.question
    assert provider.evidence[0].company_name == service.stocks["MC.PA"].name
    assert any(item.title == "Sanofi reports results" for item in provider.evidence)
    assert generated["news_statements"][0]["source_ids"] == generated["brief"]["market_news_ids"]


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


def test_search_returns_the_best_passage_for_a_parent(tmp_path):
    service = _fixture_service(tmp_path)
    service.chunks.loc[1, "parent_chunk_ids"] = '["MC.PA:filing-a#p3"]'
    service.chunks.loc[1, "chunk_content_hash"] = "different-hash"
    service.chunks.loc[1, "text"] = "Distinctive passage needleword."
    client = TestClient(create_app(root=tmp_path, service=service))
    result = client.get("/search", params={"q": "needleword", "ticker": "MC.PA"}).json()["results"][
        0
    ]
    assert result["doc_id"] == "MC.PA:filing-a#p3"
    assert result["chunk_id"] == "chunk:b"
    assert result["snippet"] == "Distinctive passage needleword."


def test_local_pdf_source_opens_through_api_with_page_anchor(tmp_path):
    service = _fixture_service(tmp_path)
    filings_dir = tmp_path / "data" / "raw" / "filings"
    filings_dir.mkdir(parents=True)
    pdf = filings_dir / "report with spaces.pdf"
    pdf.write_bytes(b"%PDF-1.4 fixture")
    service.chunks.loc[0, "source_url"] = pdf.as_uri()
    client = TestClient(create_app(root=tmp_path, service=service))

    response = client.get(
        "/search",
        params={"q": "chiffre d'affaires", "ticker": "MC.PA"},
    )
    result = response.json()["results"][0]
    assert result["source_url"] == pdf.as_uri()
    assert result["source_link"] == "http://testserver/chunks/chunk%3Aa/source#page=3"
    detail = client.get("/chunks/chunk:a").json()
    assert detail["source_link"] == result["source_link"]
    source = client.get(result["source_link"])
    assert source.status_code == 200
    assert source.content == b"%PDF-1.4 fixture"
    assert source.headers["content-type"] == "application/pdf"
    assert source.headers["content-disposition"].startswith("inline;")


def test_local_archive_download_and_unsafe_or_missing_sources(tmp_path):
    service = _fixture_service(tmp_path)
    filings_dir = tmp_path / "data" / "raw" / "filings"
    filings_dir.mkdir(parents=True)
    archive = filings_dir / "annual.xbri"
    archive.write_bytes(b"archive fixture")
    service.chunks.loc[0, "source_url"] = archive.as_uri()
    client = TestClient(create_app(root=tmp_path, service=service))

    source = client.get("/chunks/chunk:a/source")
    assert source.status_code == 200
    assert source.headers["content-disposition"].startswith("attachment;")
    assert source.content == b"archive fixture"
    assert client.get("/chunks/unknown/source").status_code == 404
    assert client.get("/chunks/chunk:b/source").status_code == 404

    outside = tmp_path / "outside.pdf"
    outside.write_bytes(b"private")
    service.chunks.loc[0, "source_url"] = outside.as_uri()
    assert client.get("/chunks/chunk:a/source").status_code == 404
    service.chunks.loc[0, "source_url"] = (filings_dir / "missing.pdf").as_uri()
    assert client.get("/chunks/chunk:a/source").status_code == 404
    service.chunks.loc[0, "source_url"] = "file://remote-host/report.pdf"
    assert client.get("/chunks/chunk:a/source").status_code == 404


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
    detail = detail_response.json()
    assert detail["text"] == "LVMH chiffre d'affaires 2025."
    assert detail["title"] == "LVMH Q1 results"
    assert detail["published_at"] == "2026-05-01T22:30:00Z"


def test_chunk_detail_includes_all_source_aliases(tmp_path):
    service = _fixture_service(tmp_path)
    service.sources.loc[len(service.sources)] = {
        "chunk_id": "chunk:a",
        "source_record_id": "MC.PA:filing-alias",
        "ticker": "MC.PA",
        "isin": "FR0000121014",
        "doc_type": "results_release",
        "published_at": pd.Timestamp("2026-05-01T22:30:00Z"),
        "source_url": "https://example.test/alias.pdf",
        "source_locator": "MC.PA:filing-alias#p3",
    }
    client = TestClient(create_app(root=tmp_path, service=service))
    aliases = client.get("/chunks/chunk:a").json()["also_in"]
    assert {(alias["filing_id"], alias["source_url"]) for alias in aliases} >= {
        ("MC.PA:filing-alias", "https://example.test/alias.pdf")
    }


def test_chunk_detail_not_found(tmp_path):
    app = create_app(root=tmp_path, service=_fixture_service(tmp_path))
    client = TestClient(app)

    response = client.get("/chunks/unknown")

    assert response.status_code == 404


def _eval_client(tmp_path):
    service = _fixture_service(tmp_path)
    directory = tmp_path / "data" / "eval"
    directory.mkdir(parents=True)
    questions = [
        {
            "id": "pilot-01",
            "question": "chiffre affaires",
            "ticker": "MC.PA",
            "type": "numeric",
            "language": "fr",
            "as_of_date": None,
            "gold_chunk_ids": ["MC.PA:filing-a#p3"],
            "reviewed": False,
        },
        {
            "id": "pilot-02",
            "question": "revenu",
            "ticker": "MC.PA",
            "type": "no_answer",
            "language": "en",
            "as_of_date": "2026-05-01",
            "gold_chunk_ids": [],
            "reviewed": False,
        },
    ]
    path = directory / "pilot_questions.jsonl"
    path.write_text("".join(json.dumps(q) + "\n" for q in questions), encoding="utf-8")
    return TestClient(create_app(root=tmp_path, service=service)), service, path


def test_eval_verdicts_are_append_only_latest_wins_and_keep_pilot(tmp_path):
    client, _, pilot = _eval_client(tmp_path)
    original = pilot.read_bytes()
    verdict = {
        "question_id": "pilot-01",
        "verdict": "other passage also valid",
        "notes": "Checked source",
        "accepted_extra_gold_ids": ["MC.PA:filing-b#p3"],
        "rejected_gold_ids": ["MC.PA:filing-a#p3"],
        "reviewer": "reviewer",
    }
    assert client.post("/eval/verdicts", json=verdict).status_code == 201
    verdict["accepted_extra_gold_ids"] = []
    verdict["rejected_gold_ids"] = []
    verdict["verdict"] = "question unclear"
    assert client.post("/eval/verdicts", json=verdict).status_code == 201
    verdict["notes"] = "More context needed"
    assert client.post("/eval/verdicts", json=verdict).status_code == 201
    result = client.get("/eval/questions").json()["questions"][0]
    assert result["gold_chunk_ids"] == ["MC.PA:filing-b#p3"]
    assert result["latest_verdict"]["notes"] == "More context needed"
    lines = (
        (tmp_path / "data" / "eval" / "review_verdicts.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert len(lines) == 3
    assert all(json.loads(line)["timestamp"].endswith("Z") for line in lines)
    assert pilot.read_bytes() == original


def test_eval_new_questions_are_append_only_and_unreviewed(tmp_path):
    client, _, _ = _eval_client(tmp_path)
    payload = {
        "question": "What is the revenue?",
        "ticker": "MC.PA",
        "doc_type": "results_release",
        "as_of_date": "2026-05-02",
        "language": "en",
        "type": "numeric",
        "answerable": True,
        "gold_chunk_ids": ["MC.PA:filing-a#p3"],
    }
    one = client.post("/eval/questions", json=payload)
    two = client.post("/eval/questions", json=payload)
    assert one.status_code == two.status_code == 201
    assert one.json()["id"].startswith("usr-")
    assert one.json()["id"] != two.json()["id"]
    assert not one.json()["reviewed"]
    assert len(client.get("/eval/questions").json()["questions"]) == 4
    records = (
        (tmp_path / "data" / "eval" / "user_questions.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert len(records) == 2
    payload["gold_chunk_ids"] = ["unknown"]
    assert client.post("/eval/questions", json=payload).status_code == 422


def test_eval_filters_and_day_cutoff_are_applied_before_ranking(tmp_path):
    client, _, _ = _eval_client(tmp_path)
    filtered = client.get(
        "/eval/questions", params={"type": "no_answer", "language": "en", "empty_gold": True}
    )
    assert [item["id"] for item in filtered.json()["questions"]] == ["pilot-02"]
    detail = client.get("/eval/questions/pilot-02", params={"variants": "bm25"}).json()
    assert detail["variants"][0]["filtered_chunks"] == 0
    assert detail["variants"][0]["results"] == []


def test_gold_candidate_generation_uses_all_variants_and_is_deduplicated(tmp_path):
    client, _, _ = _eval_client(tmp_path)
    response = client.post("/eval/gold-candidates/pilot-01")

    assert response.status_code == 200
    data = response.json()
    assert isinstance(data["candidates"], list)
    assert len({item["chunk_id"] for item in data["candidates"]}) == len(data["candidates"])
    assert len(data["candidates"]) <= 15


def test_multiple_accepted_gold_candidates_are_unioned(tmp_path):
    client, _, _ = _eval_client(tmp_path)
    for chunk_id in ("chunk:a", "chunk:b"):
        response = client.post(
            "/eval/gold-candidates/reviews",
            json={
                "question_id": "pilot-01",
                "chunk_id": chunk_id,
                "status": "accepted",
                "notes": "",
                "reviewer": "reviewer",
            },
        )
        assert response.status_code == 201

    result = client.get("/eval/questions/pilot-01", params={"variants": ""}).json()
    assert "MC.PA:filing-a#p3" in result["question"]["gold_chunk_ids"]
    assert "chunk:a" in result["question"]["gold_chunk_ids"]
    assert "chunk:b" in result["question"]["gold_chunk_ids"]


def test_comparison_question_prioritizes_target_year_and_allows_prior_quarter(tmp_path):
    service = _fixture_service(tmp_path)
    app = create_app(root=tmp_path, service=service)
    evaluation = app.state.evaluation_service
    question = QuestionSummary(
        id="pilot-comparison",
        question="What revenue did the company report in Q1 2026, compared with Q1 2025?",
        ticker="MC.PA",
        type="numeric_lookup",
        language="en",
        answerable=True,
        original_gold_ids=[],
        gold_chunk_ids=[],
        reviewed=False,
    )

    assert evaluation._evaluation_year_range(question) == (2025, 2026)

    row = service.chunks.iloc[0]
    service.filings.loc[0, "title"] = "Q1 2025 Results"
    assert evaluation._filing_matches_period(
        question,
        row,
        pd.Timestamp("2025-04-22T16:00:00Z"),
    )

    service.filings.loc[0, "title"] = "FY2025 Results"
    assert evaluation._filing_matches_period(
        question,
        row,
        pd.Timestamp("2026-02-01T16:00:00Z"),
    )

    target_score = evaluation._period_score(
        question,
        "Q1 2026 revenue was 100 million.",
    )
    comparison_score = evaluation._period_score(
        question,
        "Q1 2025 revenue was 90 million.",
    )
    assert target_score > comparison_score


def test_q1_period_filter_rejects_past_and_wrong_quarter_reports(tmp_path):
    service = _fixture_service(tmp_path)
    app = create_app(root=tmp_path, service=service)
    evaluation = app.state.evaluation_service
    question = QuestionSummary(
        id="pilot-q1",
        question="What revenue did the company report in Q1 2026?",
        ticker="MC.PA",
        type="numeric_lookup",
        language="en",
        answerable=True,
        original_gold_ids=[],
        gold_chunk_ids=[],
        reviewed=False,
    )
    row = service.chunks.iloc[0]

    service.filings.loc[0, "title"] = "FY2025 Results"
    assert not evaluation._filing_matches_period(
        question,
        row,
        pd.Timestamp("2026-02-01T10:00:00Z"),
    )

    service.filings.loc[0, "title"] = "Q3 2026 Results"
    assert not evaluation._filing_matches_period(
        question,
        row,
        pd.Timestamp("2026-11-01T10:00:00Z"),
    )

    service.filings.loc[0, "title"] = "Q1 2026 Results"
    assert not evaluation._filing_matches_period(
        question,
        row,
        pd.Timestamp("2026-03-30T16:00:00Z"),
    )
    assert evaluation._filing_matches_period(
        question,
        row,
        pd.Timestamp("2026-04-22T16:00:00Z"),
    )

    service.filings.loc[0, "title"] = "FY2026 Results"
    assert evaluation._filing_matches_period(
        question,
        row,
        pd.Timestamp("2027-02-01T10:00:00Z"),
    )


def test_gold_candidate_generation_uses_one_year_scoped_company_corpus(tmp_path):
    client, _, _ = _eval_client(tmp_path)
    response = client.post("/eval/gold-candidates/pilot-01")

    assert response.status_code == 200
    data = response.json()
    assert data["start_year"] == 2023
    assert data["end_year"] == 2026
    assert data["corpus_chunk_count"] >= 0
    assert set(data).issuperset({"corpus_chunk_count", "corpus_filing_count", "corpus_news_count"})


def test_gold_candidate_generation_includes_reviewed_status(tmp_path):
    client, service, _ = _eval_client(tmp_path)
    # Both fixture chunks share a content hash, so gold exclusion would drop them both.
    service.chunks.loc[1, "chunk_content_hash"] = "different-text-hash"
    first = client.post("/eval/gold-candidates/pilot-01")
    assert first.status_code == 200
    candidates = first.json()["candidates"]
    assert candidates
    target_chunk_id = candidates[0]["chunk_id"]
    records_path = tmp_path / "data" / "eval" / "gold_candidate_reviews.jsonl"
    records_path.parent.mkdir(parents=True, exist_ok=True)
    records_path.write_text(
        json.dumps(
            {
                "question_id": "pilot-01",
                "chunk_id": target_chunk_id,
                "status": "rejected",
                "notes": "",
                "reviewer": "reviewer",
                "timestamp": "2026-01-01T00:00:00Z",
            }
        )
        + "\n",
        encoding="utf-8",
    )

    response = client.post("/eval/gold-candidates/pilot-01")

    assert response.status_code == 200
    candidate = next(
        candidate
        for candidate in response.json()["candidates"]
        if candidate["chunk_id"] == target_chunk_id
    )
    assert candidate["status"] == "rejected"


def test_gold_candidate_reviews_are_append_only(tmp_path):
    client, _, _ = _eval_client(tmp_path)
    for status in ("rejected", "unclear", "accepted"):
        response = client.post(
            "/eval/gold-candidates/reviews",
            json={
                "question_id": "pilot-01",
                "chunk_id": "chunk:b",
                "status": status,
                "notes": status,
                "reviewer": "reviewer",
            },
        )
        assert response.status_code == 201

    records = (
        (tmp_path / "data" / "eval" / "gold_candidate_reviews.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert len(records) == 3
    assert (
        client.post(
            "/eval/gold-candidates/reviews",
            json={
                "question_id": "pilot-01",
                "chunk_id": "unknown",
                "status": "rejected",
                "reviewer": "reviewer",
            },
        ).status_code
        == 422
    )


def test_eval_gold_can_be_reviewed_without_running_a_search(tmp_path, monkeypatch):
    client, _, _ = _eval_client(tmp_path)

    def search_must_not_run(*args, **kwargs):
        raise AssertionError("Gold review must not run a retrieval method")

    monkeypatch.setattr("finagent.api.evaluation.bm25_search", search_must_not_run)
    response = client.get("/eval/questions/pilot-01", params={"variants": ""})

    assert response.status_code == 200
    assert response.json()["gold"][0]["doc_id"] == "MC.PA:filing-a#p3"
    assert response.json()["variants"] == []
    assert client.get("/eval/metrics", params={"variants": ""}).status_code == 422


def test_eval_detail_flags_gold_and_unconfirmed_equivalent(tmp_path):
    client, _, _ = _eval_client(tmp_path)
    detail = client.get("/eval/questions/pilot-01", params={"variants": "bm25"}).json()
    assert detail["gold"][0]["doc_id"] == "MC.PA:filing-a#p3"
    results = {item["doc_id"]: item for item in detail["variants"][0]["results"]}
    assert results["MC.PA:filing-a#p3"]["gold_hit"]
    assert not results["MC.PA:filing-b#p3"]["gold_hit"]
    assert "Same content hash" in results["MC.PA:filing-b#p3"]["equivalent_reason"]


def test_eval_gold_parent_shows_each_indexed_passage(tmp_path):
    client, service, _ = _eval_client(tmp_path)
    service.chunks.loc[1, "parent_chunk_ids"] = '["MC.PA:filing-a#p3"]'
    service.chunks.loc[1, "text"] = "Second passage from the same parent."
    detail = client.get("/eval/questions/pilot-01").json()
    assert {gold["chunk_id"] for gold in detail["gold"]} == {"chunk:a", "chunk:b"}
    assert {gold["doc_id"] for gold in detail["gold"]} == {"MC.PA:filing-a#p3"}


def test_eval_can_accept_one_passage_when_rejecting_its_parent(tmp_path):
    client, service, _ = _eval_client(tmp_path)
    service.chunks.loc[1, "parent_chunk_ids"] = '["MC.PA:filing-a#p3"]'
    service.chunks.loc[0, "text"] = "An unrelated passage."
    service.chunks.loc[1, "text"] = "chiffre affaires"
    record = {
        "question_id": "pilot-01",
        "verdict": "other passage also valid",
        "reviewer": "reviewer",
        "accepted_extra_gold_ids": ["chunk:b"],
        "rejected_gold_ids": ["MC.PA:filing-a#p3"],
        "timestamp": "2026-01-01T00:00:00Z",
    }
    (tmp_path / "data" / "eval" / "review_verdicts.jsonl").write_text(
        json.dumps(record) + "\n", encoding="utf-8"
    )
    result = client.get("/eval/questions/pilot-01").json()["variants"][0]["results"][0]
    assert result["chunk_id"] == "chunk:b"
    assert result["gold_hit"]
    assert client.get("/eval/legacy-metrics").json()["variants"][0]["overall"]["hit1"] == 1
    assert (
        client.post(
            "/eval/verdicts",
            json={"question_id": "pilot-01", "verdict": "question unclear", "reviewer": "reviewer"},
        ).status_code
        == 201
    )
    assert client.get("/eval/questions").json()["questions"][0]["gold_chunk_ids"] == ["chunk:b"]


def test_eval_detail_flags_duplicate_attachment_on_same_page(tmp_path):
    client, service, _ = _eval_client(tmp_path)
    service.chunks.loc[1, "chunk_content_hash"] = "different-text-hash"
    service.chunks.loc[1, "attachment_hash"] = "hash-a"
    detail = client.get("/eval/questions/pilot-01").json()
    results = {item["doc_id"]: item for item in detail["variants"][0]["results"]}
    assert "Same attachment and page" in results["MC.PA:filing-b#p3"]["equivalent_reason"]


def test_eval_metrics_are_cache_only_and_report_missing_vectors(tmp_path, monkeypatch):
    client, service, _ = _eval_client(tmp_path)
    service.embeddings = pd.DataFrame(
        [{"model_id": SMALL_MODEL, "chunk_content_hash": "text-hash", "vector": [1.0, 0.0]}]
    )
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    monkeypatch.setattr(
        OpenAIEmbeddingProvider,
        "embed",
        lambda *args: (_ for _ in ()).throw(AssertionError("Network call forbidden")),
    )
    metrics = client.get("/eval/legacy-metrics", params={"variants": "bm25,dense_small"})
    assert metrics.status_code == 200
    bm25, dense = metrics.json()["variants"]
    assert bm25["overall"]["n"] == 1
    assert dense["overall"]["n"] == 0
    assert dense["unavailable_question_ids"] == ["pilot-01"]
    assert dense["vectorized_chunks"] == 2
    filtered = client.get(
        "/eval/questions", params={"failing": True, "variant": "dense_small"}
    ).json()
    assert filtered["unavailable_for_filter"] == ["pilot-01"]


def test_eval_metrics_reuse_cached_query_without_api_key(tmp_path, monkeypatch):
    client, service, _ = _eval_client(tmp_path)
    service.embeddings = pd.DataFrame(
        [{"model_id": SMALL_MODEL, "chunk_content_hash": "text-hash", "vector": [1.0, 0.0]}]
    )
    cache = EmbeddingCache(tmp_path / "data" / "cache" / "embeddings")
    cache.put(SMALL_MODEL, hashlib.sha256(b"chiffre affaires").hexdigest(), [1.0, 0.0])
    cache.commit()
    cache.close()
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    result = client.get("/eval/legacy-metrics", params={"variants": "dense_small"}).json()[
        "variants"
    ][0]
    assert result["overall"]["n"] == 1
    assert result["unavailable_question_ids"] == []


def test_eval_concurrent_query_embedding_is_cached_once(tmp_path, monkeypatch):
    client, service, _ = _eval_client(tmp_path)
    evaluation = client.app.state.evaluation_service
    calls = []

    def embed(provider, model, texts):
        calls.append((model, texts))
        time.sleep(0.05)
        return [[1.0, 0.0]], 2

    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    monkeypatch.setattr(OpenAIEmbeddingProvider, "embed", embed)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda _: evaluation._query_vector(
                    SMALL_MODEL, "concurrent query", allow_paid=True
                ),
                range(2),
            )
        )
    assert results == [([1.0, 0.0], None), ([1.0, 0.0], None)]
    assert len(calls) == 1
    calls.clear()
    with ThreadPoolExecutor(max_workers=2) as executor:
        review = executor.submit(
            evaluation._query_vector, SMALL_MODEL, "shared query", allow_paid=True
        )
        search = executor.submit(service._get_cached_or_new_query_vector, "shared query")
        assert review.result() == ([1.0, 0.0], None)
        assert search.result() == [1.0, 0.0]
    assert len(calls) == 1


def test_eval_metrics_use_current_gold_and_correct_ranking_math(tmp_path, monkeypatch):
    client, service, _ = _eval_client(tmp_path)
    evaluation = client.app.state.evaluation_service
    first = service._to_search_result({"doc_id": "MC.PA:filing-b#p3", "score": 2})
    second = service._to_search_result({"doc_id": "MC.PA:filing-a#p3", "score": 1})
    results = [
        EvaluationResult(**first.model_dump(), gold_hit=False),
        EvaluationResult(**second.model_dump(), gold_hit=True),
    ]
    monkeypatch.setattr(
        evaluation,
        "run_variants",
        lambda question, variants, allow_paid: [
            VariantResult(variant="bm25", filtered_chunks=2, available=True, results=results)
        ],
    )
    metric = client.get("/eval/legacy-metrics").json()["variants"][0]
    assert metric["overall"] == {"n": 1, "hit1": 0.0, "recall5": 1.0, "recall10": 1.0, "mrr": 0.5}
    assert metric["by_type"]["numeric"]["n"] == 1
    assert metric["by_language"]["fr"]["n"] == 1


def test_pooled_judgments_deduplicate_undo_and_carry_over(tmp_path, monkeypatch):
    client, service, pilot = _eval_client(tmp_path)
    original = pilot.read_bytes()
    monkeypatch.setenv("OPENAI_API_KEY", "fixture-key")
    monkeypatch.setattr(
        OpenAIEmbeddingProvider,
        "embed",
        lambda *args: (_ for _ in ()).throw(AssertionError("Network call forbidden")),
    )
    payload = {"variants": ["bm25", "dense_small"], "depth": 10}
    response = client.post("/eval/pools/pilot-01", json=payload)
    assert response.status_code == 201
    pool = response.json()
    assert len(pool["candidates"]) == 1
    assert set(pool["candidates"][0]["chunk_ids"]) == {"chunk:a", "chunk:b"}
    assert pool["candidates"][0]["legacy_gold"]
    assert not pool["variants"]["dense_small"]["available"]
    first = client.get("/eval/judging/next", params={"question_id": "pilot-01"}).json()
    assert first == client.get("/eval/judging/next", params={"question_id": "pilot-01"}).json()
    assert "ranks" not in first and "score" not in first
    judgment = {
        "question_id": "pilot-01",
        "content_hash": first["content_hash"],
        "chunk_id": first["passage"]["chunk_id"],
        "label": "yes",
        "notes": "",
        "source": first["source"],
        "reviewer": "reviewer",
    }
    assert client.post("/eval/judgments", json=judgment).status_code == 201
    assert (
        client.get("/eval/judging/next", params={"question_id": "pilot-01"}).json()["judged"] == 1
    )
    service.embeddings = pd.DataFrame(
        [{"model_id": SMALL_MODEL, "chunk_content_hash": "text-hash", "vector": [1.0, 0.0]}]
    )
    cache = EmbeddingCache(tmp_path / "data" / "cache" / "embeddings")
    cache.put(SMALL_MODEL, hashlib.sha256(b"chiffre affaires").hexdigest(), [1.0, 0.0])
    cache.commit()
    cache.close()
    extended = client.post("/eval/pools/pilot-01", json={"variants": ["dense_small"], "depth": 5})
    assert extended.status_code == 201
    assert extended.json()["variants"]["dense_small"]["available"]
    assert set(extended.json()["candidates"][0]["ranks"]) == {"bm25", "dense_small"}
    assert (
        client.get("/eval/judging/next", params={"question_id": "pilot-01"}).json()["passage"]
        is None
    )
    assert client.get("/eval/judging/pilot-01/reveal").json()[0]["label"] == "yes"
    judgment["label"] = None
    assert client.post("/eval/judgments", json=judgment).status_code == 201
    assert (
        client.get("/eval/judging/next", params={"question_id": "pilot-01"}).json()["judged"] == 0
    )
    assert client.post("/eval/judgments", json=judgment).status_code == 422
    journal = tmp_path / "data" / "eval" / "relevance_judgments.jsonl"
    assert len(journal.read_text(encoding="utf-8").splitlines()) == 2
    assert (
        len((tmp_path / "data" / "eval" / "pools.jsonl").read_text(encoding="utf-8").splitlines())
        == 2
    )
    assert pilot.read_bytes() == original


def test_short_review_is_fixed_blind_and_respects_judgments_and_undo(tmp_path):
    client, _, pilot = _eval_client(tmp_path)
    original = pilot.read_bytes()
    assert client.get("/eval/quick-review/next").json() is None
    assert client.post("/eval/quick-review").status_code == 422
    assert (
        client.post("/eval/pools/pilot-01", json={"variants": ["bm25"], "depth": 10}).status_code
        == 201
    )
    pool_path = pilot.parent / "pools.jsonl"
    original_pool = pool_path.read_bytes()
    queue = client.post("/eval/quick-review").json()
    assert len(queue["items"]) == 1
    queue_path = pilot.parent / "quick_review.jsonl"
    original_queue = queue_path.read_bytes()
    assert client.post("/eval/quick-review").json() == queue
    assert queue_path.read_bytes() == original_queue
    first = client.get("/eval/quick-review/next").json()
    assert first["judged"] == 0 and first["total"] == 1
    assert "ranks" not in json.dumps(first) and "score" not in json.dumps(first)
    skipped = client.get("/eval/quick-review/next", params={"skip": first["skip_token"]}).json()
    assert skipped["passage"] is None and skipped["judged"] == 0
    judgment = {
        "question_id": first["question"]["id"],
        "content_hash": first["content_hash"],
        "chunk_id": first["passage"]["chunk_id"],
        "label": "yes",
        "notes": "fixture",
        "source": first["source"],
        "reviewer": "reviewer",
    }
    assert client.post("/eval/judgments", json=judgment).status_code == 201
    finished = client.get("/eval/quick-review/next").json()
    assert finished["judged"] == 1 and finished["passage"] is None
    judgment["label"] = None
    assert client.post("/eval/judgments", json=judgment).status_code == 201
    assert client.get("/eval/quick-review/next").json() == first
    assert len((pilot.parent / "relevance_judgments.jsonl").read_text().splitlines()) == 2
    assert queue_path.read_bytes() == original_queue
    assert pool_path.read_bytes() == original_pool
    assert pilot.read_bytes() == original


def test_short_review_stratifies_excludes_judged_and_does_not_replace_items(tmp_path):
    client, _, pilot = _eval_client(tmp_path)
    assert (
        client.post("/eval/pools/pilot-01", json={"variants": ["bm25"], "depth": 10}).status_code
        == 201
    )
    pool_path = pilot.parent / "pools.jsonl"
    base = json.loads(pool_path.read_text(encoding="utf-8").splitlines()[0])
    candidate = base["candidates"][0]
    snapshots = []
    for question_id in ("pilot-01", "pilot-02"):
        pool = dict(base, question_id=question_id, pool_id=f"pool-{question_id}")
        pool["candidates"] = [dict(candidate, content_hash=f"{question_id}-{i}") for i in range(40)]
        snapshots.append(pool)
    with pool_path.open("a", encoding="utf-8") as file:
        for pool in snapshots:
            file.write(json.dumps(pool) + "\n")
    judgment = {
        "question_id": "pilot-01",
        "content_hash": "pilot-01-0",
        "chunk_id": "chunk:a",
        "label": "yes",
        "notes": "",
        "source": "pool",
        "reviewer": "reviewer",
        "timestamp": "2026-01-01T00:00:00Z",
    }
    journal = pilot.parent / "relevance_judgments.jsonl"
    journal.write_text(json.dumps(judgment) + "\n", encoding="utf-8")
    original_journal = journal.read_bytes()
    original_pools = pool_path.read_bytes()
    queue = client.post("/eval/quick-review").json()
    items = queue["items"]
    assert len(items) == 60
    assert len({(i["question_id"], i["content_hash"]) for i in items}) == 60
    assert sum(i["question_id"] == "pilot-01" for i in items) == 30
    assert all(i["content_hash"] != "pilot-01-0" for i in items)
    assert [i["question_id"] for i in items[:4]] == ["pilot-02", "pilot-01", "pilot-02", "pilot-01"]
    assert client.post("/eval/quick-review").json() == queue
    other, _, other_pilot = _eval_client(tmp_path / "other")
    (other_pilot.parent / "pools.jsonl").write_bytes(original_pools)
    (other_pilot.parent / "relevance_judgments.jsonl").write_bytes(original_journal)
    assert other.post("/eval/quick-review").json()["items"] == items
    assert journal.read_bytes() == original_journal
    assert pool_path.read_bytes() == original_pools


def test_short_review_survives_pool_extension_and_reports_missing_candidate(tmp_path):
    client, _, pilot = _eval_client(tmp_path)
    payload = {"variants": ["bm25"], "depth": 10}
    client.post("/eval/pools/pilot-01", json=payload).raise_for_status()
    client.post("/eval/quick-review").raise_for_status()
    before = client.get("/eval/quick-review/next").json()
    client.post("/eval/pools/pilot-01", json=payload).raise_for_status()
    assert client.get("/eval/quick-review/next").json() == before
    path = pilot.parent / "pools.jsonl"
    latest = json.loads(path.read_text(encoding="utf-8").splitlines()[-1])
    latest["candidates"] = []
    with path.open("a", encoding="utf-8") as file:
        file.write(json.dumps(latest) + "\n")
    response = client.get("/eval/quick-review/next")
    assert response.status_code == 422
    assert "no longer in the pool" in response.json()["detail"]


def test_pool_metrics_strict_lenient_and_unjudged():
    from datetime import datetime

    from finagent.api.pooled import Coverage, Judgment

    pool = Pool(
        pool_id="p",
        question_id="q",
        created_at=datetime.now(UTC),
        variants={
            "bm25": Coverage(
                depth=10, filtered_chunks=3, vectorized_chunks=None, available=True, warnings=[]
            )
        },
        candidates=[
            PoolCandidate(
                content_hash="a",
                chunk_id="a",
                chunk_ids=["a"],
                aliases=[],
                ranks={"bm25": Rank(rank=1, score=3)},
            ),
            PoolCandidate(
                content_hash="b",
                chunk_id="b",
                chunk_ids=["b"],
                aliases=[],
                ranks={"bm25": Rank(rank=2, score=2)},
            ),
            PoolCandidate(
                content_hash="c",
                chunk_id="c",
                chunk_ids=["c"],
                aliases=[],
                ranks={"bm25": Rank(rank=3, score=1)},
            ),
        ],
    )
    judgments = {
        ("q", "a"): Judgment(
            question_id="q",
            content_hash="a",
            chunk_id="a",
            label="partial",
            source="pool",
            reviewer="r",
            timestamp=datetime.now(UTC),
        ),
        ("q", "b"): Judgment(
            question_id="q",
            content_hash="b",
            chunk_id="b",
            label="yes",
            source="pool",
            reviewer="r",
            timestamp=datetime.now(UTC),
        ),
    }
    strict = _score(pool, "bm25", judgments, lenient=False)
    assert strict["hit1"] == 0
    assert strict["precision5"] == 0.2
    assert strict["recall5"] == 1
    assert strict["mrr"] == 0.5
    assert strict["ndcg10"] == pytest.approx(1 / math.log2(3))
    assert strict["unjudged10"] == 1
    lenient = _score(pool, "bm25", judgments, lenient=True)
    assert lenient["hit1"] == 1
    assert lenient["precision5"] == 0.4
    assert lenient["recall10"] == 1
    assert lenient["ndcg10"] == pytest.approx(1)
    pool.variants["bm25"].depth = 5
    limited = _score(pool, "bm25", judgments, lenient=False)
    assert limited["precision5"] == 0.2
    assert limited["precision10"] is None
    assert limited["recall10"] is None
    assert limited["unjudged10"] is None
    assert limited["ndcg10"] is None


def test_pool_manual_passage_and_reindex_keep_judgment(tmp_path):
    client, service, _ = _eval_client(tmp_path)
    service.chunks.loc[1, "chunk_content_hash"] = "another-hash"
    pool = client.post("/eval/pools/pilot-02", json={"variants": ["bm25"], "depth": 10}).json()
    assert pool["variants"]["bm25"]["filtered_chunks"] == 0
    assert pool["candidates"] == []
    manual = client.post("/eval/pools/pilot-02/manual", json={"chunk_id": "chunk:b"})
    assert manual.status_code == 201
    next_passage = client.get("/eval/judging/next", params={"question_id": "pilot-02"}).json()
    assert next_passage["source"] == "manual"
    judgment = {
        "question_id": "pilot-02",
        "content_hash": next_passage["content_hash"],
        "chunk_id": next_passage["passage"]["chunk_id"],
        "label": "wrong_scope",
        "source": "manual",
        "reviewer": "reviewer",
    }
    assert client.post("/eval/judgments", json=judgment).status_code == 201
    service.chunks.loc[1, "chunk_id"] = "chunk:reindexed"
    client.app.state.retrieval_service._hash_rows = None
    client.app.state.retrieval_service._parent_rows = None
    assert client.get("/eval/progress").json()[1]["judged"] == 1
    judgment["chunk_id"] = "chunk:reindexed"
    judgment["label"] = None
    assert client.post("/eval/judgments", json=judgment).status_code == 201
    next_passage = client.get("/eval/judging/next", params={"question_id": "pilot-02"}).json()
    assert next_passage["passage"]["chunk_id"] == "chunk:reindexed"


def test_pool_shuffle_proposals_and_unjudged_metrics(tmp_path):
    client, service, _ = _eval_client(tmp_path)
    service.chunks.loc[1, "chunk_content_hash"] = "another-hash"
    proposals = tmp_path / "data" / "eval" / "gold_proposals.jsonl"
    proposals.write_text(
        json.dumps({"question_id": "pilot-01", "proposed_gold_chunk_ids": ["chunk:b"]}) + "\n",
        encoding="utf-8",
    )
    pool = client.post("/eval/pools/pilot-01", json={"variants": ["bm25"], "depth": 10}).json()
    assert len(pool["candidates"]) == 2
    assert next(c for c in pool["candidates"] if c["content_hash"] == "another-hash")["proposal"]
    expected = sorted(
        [c["content_hash"] for c in pool["candidates"]],
        key=lambda item: hashlib.sha256(f"pilot-01:{pool['pool_id']}:{item}".encode()).hexdigest(),
    )
    first = client.get("/eval/judging/next", params={"question_id": "pilot-01"}).json()
    second = client.get(
        "/eval/judging/next", params={"question_id": "pilot-01", "skip": first["content_hash"]}
    ).json()
    assert [first["content_hash"], second["content_hash"]] == expected
    result = client.get("/eval/metrics", params={"variants": "bm25"}).json()["variants"][0]
    assert result["pool_ids"]["pilot-01"] == pool["pool_id"]
    assert result["strict"]["overall"]["unjudged10"] == 2
    assert result["strict"]["overall"]["recall10"] is None
    assert result["strict"]["overall"]["relevant_n10"] == 0
