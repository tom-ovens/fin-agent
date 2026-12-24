import re
from pathlib import Path

import pandas as pd
import pytest

pytestmark = pytest.mark.local_data


def test_esef_audit_corpus_has_expected_source_share():
    chunks_path = Path("data/parquet/retrieval_chunks.parquet")
    if not chunks_path.is_file():
        pytest.skip("retrieval index not present")

    chunks = pd.read_parquet(chunks_path)
    esef = chunks.loc[chunks["source_type"].eq("annual_report_esef")]

    assert len(esef) >= 68_000
    assert len(esef) == 80_138
    assert int(esef["text"].fillna("").map(len).sum()) == 114_915_812


@pytest.mark.parametrize(
    "marker",
    [
        r"xbrli:unit",
        r"xbrli:context",
        r"unitref",
        r"contextref",
        r"xmlns:xbrli",
        r"ix:header",
        r"ix:hidden",
    ],
)
def test_esef_passages_do_not_leak_exact_xbrl_markers(marker):
    chunks_path = Path("data/parquet/retrieval_chunks.parquet")
    if not chunks_path.is_file():
        pytest.skip("retrieval index not present")

    chunks = pd.read_parquet(chunks_path)
    esef = chunks.loc[chunks["source_type"].eq("annual_report_esef")]

    matches = sum(
        bool(re.search(marker, text, re.IGNORECASE)) for text in esef["text"].fillna("").astype(str)
    )
    assert matches == 0


def test_cached_small_vectors_cover_only_existing_partial_corpus():
    embeddings_path = Path("data/parquet/chunk_embeddings.parquet")
    chunks_path = Path("data/parquet/retrieval_chunks.parquet")
    if not embeddings_path.is_file() or not chunks_path.is_file():
        pytest.skip("retrieval embeddings or chunks not present")

    embeddings = pd.read_parquet(embeddings_path)
    chunks = pd.read_parquet(chunks_path)
    small = embeddings.loc[embeddings["model_id"].eq("text-embedding-3-small")]

    coverage = len(set(small["chunk_content_hash"]) & set(chunks["chunk_content_hash"])) / len(
        chunks
    )
    assert 0 < coverage < 1
