import zipfile
from datetime import UTC, date, datetime

import pandas as pd

from finagent.retrieval.chunker import (
    chunk_text,
    is_boilerplate_candidate,
    is_low_text,
)
from finagent.retrieval.embeddings import EmbeddingCache, embed_uncached
from finagent.retrieval.evaluation import calculate_gold_metrics, resolve_gold_to_ranked_ids
from finagent.retrieval.ingestion import build_deferred_esef_corpus
from finagent.retrieval.models import ChunkSource, RetrievalChunk
from finagent.retrieval.query import (
    build_multi_queries,
    expand_metric_query,
    normalize_reporting_period,
    parse_reporting_period,
)
from finagent.retrieval.search import (
    bm25_search,
    dense_search,
    multi_query_fusion,
    parse_as_of,
    period_rerank,
    prefilter_chunks,
    reciprocal_rank_fusion,
)
from finagent.retrieval.storage import (
    read_chunk_sources,
    read_retrieval_chunks,
    upsert_chunk_sources,
    upsert_retrieval_chunks,
)


def test_chunker_boundaries_overlap_and_quality_flags():
    text = "Heading\n\n" + ("a" * 900) + "\n\n" + ("b" * 900) + "\n\nRisk factors are disclosed."
    chunks = chunk_text(text, target_characters=100, overlap_characters=20)

    assert len(chunks) > 1
    assert all(0 < len(chunk) <= 100 for chunk in chunks)
    assert is_low_text("  x")
    assert is_boilerplate_candidate("Forward-looking statements are uncertain")


def test_build_multi_queries_adds_company_and_period_variants():
    queries = build_multi_queries(
        "Quel est le chiffre d'affaires ?",
        ticker="MC.PA",
        company_name="LVMH",
        reporting_period="FY2025",
    )

    assert len(queries) == 3
    assert all("LVMH" in query or "MC.PA" in query for query in queries[1:])
    assert any("FY2025" in query for query in queries)


def test_query_scope_parses_french_and_metric_terms():
    assert parse_reporting_period("Quel est le chiffre du T1 2026 ?") == "Q1 2026"
    assert parse_reporting_period("Résultats du premier semestre 2025") == "H1 2025"
    assert parse_reporting_period("Quel est le bénéfice annuel 2024 ?") == "FY2024"
    assert parse_reporting_period("Quels sont les résultats 2025 ?") == "FY2025"
    assert normalize_reporting_period("H1 2025") == "H1 2025"
    assert normalize_reporting_period("2025") == "FY2025"
    assert normalize_reporting_period(pd.NA) is None
    expanded = expand_metric_query("Quel est le chiffre d'affaires du T1 2026 ?")
    assert "chiffre" in expanded
    assert "affaires" in expanded


def test_retrieval_upsert_is_idempotent_and_removes_stale_alias(tmp_path):
    chunk_path = tmp_path / "retrieval_chunks.parquet"
    source_path = tmp_path / "chunk_sources.parquet"
    chunk = RetrievalChunk(
        chunk_id="chunk:1",
        parent_chunk_ids=["AMF:1#p1#c0"],
        source_type="filing",
        ticker="AI.PA",
        isin="FR0000120073",
        doc_type="results_release",
        published_at=datetime(2026, 1, 1, tzinfo=UTC),
        reporting_period="FY2025",
        language="fr",
        page_number=1,
        source_url="https://example.test/report.pdf",
        source_locator="AMF:1#p1",
        chunk_content_hash="abc",
        text="Revenue reported",
    )
    source = ChunkSource(
        chunk_id="chunk:1",
        source_record_id="AMF:1",
        ticker="AI.PA",
        isin="FR0000120073",
        doc_type="results_release",
        published_at=datetime(2026, 1, 1, tzinfo=UTC),
        source_url="https://example.test/report.pdf",
        source_locator="AMF:1#p1",
    )

    assert upsert_retrieval_chunks([chunk], chunk_path) == 1
    assert upsert_retrieval_chunks([chunk], chunk_path) == 1
    assert upsert_chunk_sources([source], source_path) == 1
    assert upsert_chunk_sources([source], source_path) == 1
    assert len(read_retrieval_chunks(chunk_path)) == 1
    assert len(read_chunk_sources(source_path)) == 1

    replacement = source.model_copy(update={"source_locator": "AMF:1#p2"})
    assert upsert_chunk_sources([replacement], source_path) == 1
    stored = read_chunk_sources(source_path)
    assert set(stored["source_locator"]) == {"AMF:1#p2"}


def test_as_of_is_end_of_europe_paris_day():
    cutoff = parse_as_of(date(2026, 1, 1))
    assert cutoff.isoformat().startswith("2026-01-01")
    assert cutoff.hour == 23
    assert cutoff.minute == 59
    assert cutoff.tzinfo.key == "Europe/Paris"


def test_as_of_filters_at_paris_midnight_across_daylight_saving():
    chunks = pd.DataFrame(
        [
            {"published_at": "2026-03-29T21:59:59Z"},
            {"published_at": "2026-03-29T22:00:00Z"},
            {"published_at": "2026-10-25T22:59:59Z"},
            {"published_at": "2026-10-25T23:00:00Z"},
        ]
    )
    spring = prefilter_chunks(chunks, as_of=date(2026, 3, 29))
    autumn = prefilter_chunks(chunks, as_of=date(2026, 10, 25))
    assert spring.index.tolist() == [0]
    assert autumn.index.tolist() == [0, 1, 2]


def test_filters_apply_before_ranking():
    chunks = pd.DataFrame(
        [
            {
                "chunk_id": "1",
                "parent_chunk_ids": '["doc1"]',
                "source_type": "filing",
                "ticker": "AI.PA",
                "isin": "FR0000120073",
                "doc_type": "results_release",
                "published_at": pd.Timestamp("2026-01-01T22:00:00Z"),
                "reporting_period": "FY2025",
                "language": "en",
                "page_number": 1,
                "page_label": None,
                "source_url": "https://example.test/1",
                "source_locator": "doc1",
                "attachment_hash": "a",
                "chunk_content_hash": "h1",
                "chunker_version": "passage-v1",
                "text": "Revenue growth",
                "low_text": False,
                "is_boilerplate_candidate": False,
            },
            {
                "chunk_id": "2",
                "parent_chunk_ids": '["doc2"]',
                "source_type": "news",
                "ticker": None,
                "isin": None,
                "doc_type": "press",
                "published_at": pd.Timestamp("2026-01-02T10:00:00Z"),
                "reporting_period": None,
                "language": "fr",
                "page_number": None,
                "page_label": None,
                "source_url": "https://example.test/2",
                "source_locator": "doc2",
                "attachment_hash": None,
                "chunk_content_hash": "h2",
                "chunker_version": "passage-v1",
                "text": "Revenue growth",
                "low_text": False,
                "is_boilerplate_candidate": False,
            },
        ]
    )

    ai = prefilter_chunks(chunks, ticker="AI.PA", as_of=date(2026, 1, 1))
    untagged = prefilter_chunks(chunks, ticker="AI.PA", include_untagged=True)

    assert len(ai) == 1
    assert set(untagged["ticker"].fillna("untagged")) == {"AI.PA", "untagged"}


def test_period_rerank_prioritizes_target_year():
    ranking = [
        {"doc_id": "a", "score": 3.0, "text": "Q1 2025 revenue was 90 million"},
        {"doc_id": "b", "score": 2.0, "text": "Q1 2026 revenue was 100 million"},
    ]
    reranked = period_rerank(
        ranking,
        "What was Q1 2026 revenue?",
        "Q1 2026",
        limit=10,
    )
    assert reranked[0]["doc_id"] == "b"
    assert reranked[0]["mode"] == "period_rerank"


def test_rrf_uses_per_path_ranks():
    bm25 = [{"doc_id": "a", "score": 3.0, "text": "A"}]
    dense = [{"doc_id": "b", "score": 0.9, "text": "B"}]
    fused = reciprocal_rank_fusion(bm25, dense, k=60, limit=10)

    assert [row["doc_id"] for row in fused] == ["a", "b"]
    assert fused[0]["bm25_rank"] == 1
    assert fused[0]["dense_rank"] is None


def test_multi_query_fusion_deduplicates_and_counts_query_matches():
    first = [{"doc_id": "a", "chunk_id": "chunk-a", "score": 3.0, "text": "A"}]
    second = [
        {"doc_id": "b", "chunk_id": "chunk-b", "score": 2.0, "text": "B"},
        {"doc_id": "a", "chunk_id": "chunk-a", "score": 1.0, "text": "A"},
    ]
    fused = multi_query_fusion([first, second], k=60, limit=10)

    assert fused[0]["doc_id"] == "a"
    assert fused[0]["query_matches"] == 2
    assert {row["doc_id"] for row in fused} == {"a", "b"}


def test_gold_metrics_include_recall_mrr_ndcg_and_filters():
    questions = [
        {
            "id": "q1",
            "gold_chunk_ids": ["gold-a", "gold-b"],
            "ticker": "AI.PA",
            "as_of_date": "2026-01-01",
        },
        {
            "id": "q2",
            "gold_chunk_ids": [],
            "ticker": "AI.PA",
            "as_of_date": None,
        },
    ]
    variants = {
        "q1": {
            "bm25": [
                {"doc_id": "wrong", "ticker": "AI.PA", "published_at": "2026-01-01"},
                {"doc_id": "gold-a", "ticker": "AI.PA", "published_at": "2026-01-01"},
                {"doc_id": "gold-b", "ticker": "AI.PA", "published_at": "2026-01-01"},
            ],
        },
        "q2": {
            "bm25": [
                {"doc_id": "wrong", "ticker": "AI.PA", "published_at": "2026-01-01"},
            ],
        },
    }

    report = calculate_gold_metrics(questions, variants)
    metrics = report["variants"]["bm25"]

    assert metrics["n"] == 1
    assert metrics["hit1"] == 0.0
    assert metrics["recall5"] == 1.0
    assert metrics["recall10"] == 1.0
    assert metrics["mrr"] == 0.5
    assert metrics["ndcg10"] > 0.0
    assert metrics["empty_gold_with_candidates"] == 1


def test_search_finds_distinct_parents_beyond_many_passages_of_one_parent():
    rows = []
    for index in range(13):
        rows.append(
            {
                "chunk_id": f"chunk-{index}",
                "chunk_content_hash": f"hash-{index}",
                "parent_chunk_ids": '["parent-1"]' if index < 12 else '["parent-2"]',
                "source_type": "filing",
                "ticker": "AI.PA",
                "doc_type": "results_release",
                "published_at": None,
                "language": "en",
                "page_number": 1,
                "source_url": "https://example.test/report.pdf",
                "source_locator": "filing",
                "text": "revenue " * (8 if index < 12 else 1),
            }
        )
    chunks = pd.DataFrame(rows)
    embeddings = pd.DataFrame(
        [
            {
                "chunk_content_hash": f"hash-{index}",
                "vector": [1.0, 0.0] if index < 12 else [0.8, 0.6],
            }
            for index in range(13)
        ]
    )
    bm25 = bm25_search(chunks, "revenue", limit=2)
    dense = dense_search(chunks, embeddings, [1.0, 0.0], limit=2)
    assert [result["doc_id"] for result in bm25] == ["parent-1", "parent-2"]
    assert [result["doc_id"] for result in dense] == ["parent-1", "parent-2"]


def test_embedding_cache_reuses_exact_text(tmp_path):
    cache = EmbeddingCache(tmp_path)

    class MockProvider:
        def embed(self, model_id: str, texts: list[str]) -> tuple[list[list[float]], int]:
            assert model_id == "mock-model"
            return [[0.1, 0.2] for _ in texts], len(texts)

    chunks = [
        type(
            "Chunk",
            (),
            {"chunk_content_hash": "h1", "text": "Revenue"},
        )()
    ]
    first = embed_uncached(chunks, "mock-model", MockProvider(), cache)
    cache.commit()
    second = embed_uncached(chunks, "mock-model", MockProvider(), cache)
    cache.close()

    assert len(first) == len(second) == 1
    assert first[0].vector == [0.1, 0.2]


def test_deferred_esef_indexes_fixture_and_leaves_non_esef_skipped(tmp_path):
    data = tmp_path / "data"
    raw = data / "raw" / "filings"
    parquet = data / "parquet"
    raw.mkdir(parents=True)
    parquet.mkdir(parents=True)

    esef_path = raw / "fixture_esef.zip"
    xhtml = (
        '<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">'
        "<head><title>Fixture report</title></head>"
        "<body><h1>Financial statements</h1>"
        "<table><tr><th>Revenue</th><td>100</td></tr></table>"
        "</body></html>"
    )
    with zipfile.ZipFile(esef_path, "w") as archive:
        archive.writestr("META-INF/test.xml", "<test />")
        archive.writestr("reports/fixture.xhtml", xhtml)

    non_esef_path = raw / "fixture_non_esef.zip"
    with zipfile.ZipFile(non_esef_path, "w") as archive:
        archive.writestr("fixture.htm", "<html><body><p>SEC-style HTML</p></body></html>")
        archive.writestr("fixture_pre.xml", "<xbrl />")

    filings = pd.DataFrame(
        [
            {
                "filing_id": "FIXTURE:esef",
                "ticker": "AI.PA",
                "isin": "FR0000120073",
                "extraction_status": "deferred",
                "raw_path": str(esef_path),
                "attachment_url": "https://example.test/esef.zip",
                "published_at": pd.Timestamp("2026-03-01T12:00:00Z"),
                "reporting_period": "FY2025",
            },
            {
                "filing_id": "FIXTURE:non-esef",
                "ticker": "SAN.PA",
                "isin": "FR0000120578",
                "extraction_status": "deferred",
                "raw_path": str(non_esef_path),
                "attachment_url": "https://example.test/non-esef.zip",
                "published_at": pd.Timestamp("2026-03-01T12:00:00Z"),
                "reporting_period": "FY2025",
            },
        ]
    )
    filings.to_parquet(parquet / "filings.parquet", index=False)

    chunks, sources, report, elapsed = build_deferred_esef_corpus(tmp_path)

    assert elapsed >= 0
    assert chunks
    assert sources
    assert all(chunk.source_type == "annual_report_esef" for chunk in chunks)
    assert {item["filing_id"] for item in report} == {
        "FIXTURE:esef",
        "FIXTURE:non-esef",
    }
    by_id = {item["filing_id"]: item for item in report}
    assert by_id["FIXTURE:esef"]["status"] == "indexed"
    assert by_id["FIXTURE:non-esef"]["status"] == "non_esef_skipped"
    assert by_id["FIXTURE:esef"]["text_length"] > 0
    assert by_id["FIXTURE:esef"]["passages"] > 0


def test_deferred_esef_second_run_is_incremental(tmp_path):
    data = tmp_path / "data"
    raw = data / "raw" / "filings"
    parquet = data / "parquet"
    raw.mkdir(parents=True)
    parquet.mkdir(parents=True)
    package = raw / "fixture_esef.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr(
            "META-INF/test.xml",
            "<test />",
        )
        archive.writestr(
            "reports/fixture.xhtml",
            '<html xmlns:ix="http://www.xbrl.org/2013/inlineXBRL">'
            "<body><h1>Fixture</h1><table><tr><td>Value</td></tr></table></body></html>",
        )
    pd.DataFrame(
        [
            {
                "filing_id": "FIXTURE:esef",
                "ticker": "AI.PA",
                "isin": "FR0000120073",
                "extraction_status": "deferred",
                "raw_path": str(package),
                "attachment_url": "https://example.test/esef.zip",
                "published_at": pd.Timestamp("2026-03-01T12:00:00Z"),
                "reporting_period": "FY2025",
            }
        ]
    ).to_parquet(parquet / "filings.parquet", index=False)

    first_chunks, first_sources, first_report, _ = build_deferred_esef_corpus(tmp_path)
    second_chunks, second_sources, second_report, _ = build_deferred_esef_corpus(
        tmp_path,
        existing_source_record_ids={"FIXTURE:esef"},
    )

    assert len(first_chunks) == len(first_sources) >= 1
    assert first_report[0]["status"] == "indexed"
    assert second_chunks == []
    assert second_sources == []
    assert second_report[0]["status"] == "already_indexed"


def test_resolve_gold_maps_passage_ids_to_ranked_parent_ids():
    chunks = pd.DataFrame(
        {
            "chunk_id": ["chunk:a", "chunk:b", "chunk:c"],
            "parent_chunk_ids": ['["F1#p1#c0"]', '["F1#p1#c0"]', '["F1#p2#c0", "F2#p1#c0"]'],
        }
    )
    questions = [
        {"id": "q1", "gold_chunk_ids": ["F1#p1#c0", "chunk:a", "chunk:b", "chunk:c"]},
        {"id": "q2", "gold_chunk_ids": ["chunk:missing"]},
        {"id": "q3", "gold_chunk_ids": []},
    ]

    resolved, counts = resolve_gold_to_ranked_ids(questions, chunks)

    assert resolved[0]["gold_chunk_ids"] == ["F1#p1#c0", "F1#p2#c0", "F2#p1#c0"]
    assert resolved[1]["gold_chunk_ids"] == ["chunk:missing"]
    assert resolved[2]["gold_chunk_ids"] == []
    assert counts == {"gold_ids": 5, "resolved": 4, "unresolved": 1}
    assert questions[0]["gold_chunk_ids"][1] == "chunk:a"


def test_mixed_granularity_gold_is_fully_recallable_after_resolution():
    chunks = pd.DataFrame({"chunk_id": ["chunk:a"], "parent_chunk_ids": ['["F1#p1#c0"]']})
    questions = [{"id": "q1", "gold_chunk_ids": ["F1#p1#c0", "chunk:a"], "ticker": "AI.PA"}]
    variants = {
        "q1": {"bm25": [{"doc_id": "F1#p1#c0", "ticker": "AI.PA", "published_at": "2026-01-01"}]}
    }

    raw = calculate_gold_metrics(questions, variants)["variants"]["bm25"]
    resolved, _ = resolve_gold_to_ranked_ids(questions, chunks)
    fixed = calculate_gold_metrics(resolved, variants)["variants"]["bm25"]

    assert raw["recall5"] == 0.5
    assert fixed["recall5"] == 1.0
    assert fixed["hit1"] == 1.0
