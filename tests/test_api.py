import hashlib
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from finagent.api.app import create_app
from finagent.api.eval_models import EvaluationResult, VariantResult
from finagent.api.pooled import Pool, PoolCandidate, Rank, _score
from finagent.api.service import RetrievalService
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
    assert detail_response.json()["text"] == "LVMH chiffre d'affaires 2025."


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
    assert client.post("/eval/verdicts", json=verdict).status_code == 422
    verdict["accepted_extra_gold_ids"] = []
    verdict["rejected_gold_ids"] = []
    verdict["verdict"] = "question unclear"
    assert client.post("/eval/verdicts", json=verdict).status_code == 201
    verdict["notes"] = "More context needed"
    assert client.post("/eval/verdicts", json=verdict).status_code == 201
    result = client.get("/eval/questions").json()["questions"][0]
    assert result["gold_chunk_ids"] == ["MC.PA:filing-a#p3"]
    assert result["latest_verdict"]["notes"] == "More context needed"
    lines = (
        (tmp_path / "data" / "eval" / "review_verdicts.jsonl")
        .read_text(encoding="utf-8")
        .splitlines()
    )
    assert len(lines) == 2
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


def test_pool_metrics_strict_lenient_and_unjudged():
    from datetime import UTC, datetime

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
