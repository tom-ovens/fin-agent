"""Idempotent Parquet storage for retrieval chunks, aliases and vectors."""

import os
import tempfile
from pathlib import Path

import pandas as pd

from finagent.retrieval.models import ChunkEmbedding, ChunkSource, RetrievalChunk

RETRIEVAL_CHUNKS_COLUMNS = tuple(RetrievalChunk.model_fields)
CHUNK_SOURCES_COLUMNS = tuple(ChunkSource.model_fields)
CHUNK_EMBEDDINGS_COLUMNS = tuple(ChunkEmbedding.model_fields)


def upsert_retrieval_chunks(chunks: list[RetrievalChunk], path: Path) -> int:
    incoming = pd.DataFrame(
        [_chunk_row(chunk) for chunk in chunks],
        columns=RETRIEVAL_CHUNKS_COLUMNS,
    )
    if incoming.empty:
        return len(pd.read_parquet(path)) if path.exists() else 0
    if path.exists():
        existing = pd.read_parquet(path)
        for column in ("section_title", "parent_context"):
            if column not in existing.columns:
                existing[column] = None
        missing = set(RETRIEVAL_CHUNKS_COLUMNS) - set(existing.columns)
        if missing:
            raise ValueError(
                f"Stored retrieval chunks are missing columns: {', '.join(sorted(missing))}"
            )
        incoming = pd.concat(
            [existing.loc[:, RETRIEVAL_CHUNKS_COLUMNS], incoming], ignore_index=True
        )

    if "published_at" in incoming:
        incoming["published_at"] = pd.to_datetime(
            incoming["published_at"], utc=True, errors="raise"
        )
    incoming["parent_chunk_ids"] = incoming["parent_chunk_ids"].map(_json_list)
    incoming = incoming.drop_duplicates(subset=["chunk_id"], keep="last")
    incoming = incoming.sort_values(["source_type", "doc_type", "chunk_id"]).reset_index(drop=True)
    _write_parquet_atomically(incoming, path)
    return len(incoming)


def upsert_chunk_sources(sources: list[ChunkSource], path: Path) -> int:
    incoming = pd.DataFrame(
        [_source_row(source) for source in sources],
        columns=CHUNK_SOURCES_COLUMNS,
    )
    if incoming.empty:
        return len(pd.read_parquet(path)) if path.exists() else 0

    source_record_ids = set(incoming["source_record_id"].dropna().astype(str))
    if path.exists():
        existing = pd.read_parquet(path)
        missing = set(CHUNK_SOURCES_COLUMNS) - set(existing.columns)
        if missing:
            raise ValueError(
                f"Stored chunk sources are missing columns: {', '.join(sorted(missing))}"
            )
        existing = existing.loc[~existing["source_record_id"].astype(str).isin(source_record_ids)]
        incoming = pd.concat([existing.loc[:, CHUNK_SOURCES_COLUMNS], incoming], ignore_index=True)

    if "published_at" in incoming:
        incoming["published_at"] = pd.to_datetime(
            incoming["published_at"], utc=True, errors="raise"
        )
    incoming = incoming.drop_duplicates(
        subset=["chunk_id", "source_record_id", "source_locator", "ticker"],
        keep="last",
    )
    incoming = incoming.sort_values(
        ["source_record_id", "source_locator", "chunk_id"],
        kind="mergesort",
    ).reset_index(drop=True)
    _write_parquet_atomically(incoming, path)
    return len(incoming)


def upsert_chunk_embeddings(embeddings: list[ChunkEmbedding], path: Path) -> int:
    incoming = pd.DataFrame(
        [_embedding_row(embedding) for embedding in embeddings],
        columns=CHUNK_EMBEDDINGS_COLUMNS,
    )
    if incoming.empty:
        return len(pd.read_parquet(path)) if path.exists() else 0
    if path.exists():
        existing = pd.read_parquet(path)
        missing = set(CHUNK_EMBEDDINGS_COLUMNS) - set(existing.columns)
        if missing:
            raise ValueError(
                f"Stored chunk embeddings are missing columns: {', '.join(sorted(missing))}"
            )
        incoming = pd.concat(
            [existing.loc[:, CHUNK_EMBEDDINGS_COLUMNS], incoming], ignore_index=True
        )
    incoming = incoming.drop_duplicates(
        subset=["model_id", "chunk_content_hash"],
        keep="last",
    )
    incoming = incoming.sort_values(
        ["model_id", "chunk_content_hash"],
        kind="mergesort",
    ).reset_index(drop=True)
    _write_parquet_atomically(incoming, path)
    return len(incoming)


def read_retrieval_chunks(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path)


def read_chunk_sources(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path)


def read_chunk_embeddings(path: Path) -> pd.DataFrame:
    return pd.read_parquet(path)


def remove_chunk_sources(
    source_record_ids: set[str],
    chunks_path: Path,
    sources_path: Path,
) -> tuple[int, int]:
    """Remove source aliases and chunks no longer referenced by any alias."""

    removed_sources = 0
    removed_chunks = 0
    if sources_path.is_file():
        sources = pd.read_parquet(sources_path)
        mask = sources["source_record_id"].astype(str).isin(source_record_ids)
        removed_sources = int(mask.sum())
        retained_sources = sources.loc[~mask].copy()
        _write_parquet_atomically(retained_sources, sources_path)

        if chunks_path.is_file():
            chunks = pd.read_parquet(chunks_path)
            retained_chunk_ids = set(retained_sources["chunk_id"].dropna().astype(str))
            mask = ~chunks["chunk_id"].astype(str).isin(retained_chunk_ids)
            removed_chunks = int(mask.sum())
            retained_chunks = chunks.loc[~mask].copy()
            _write_parquet_atomically(retained_chunks, chunks_path)
    return removed_sources, removed_chunks


def _chunk_row(chunk: RetrievalChunk) -> dict[str, object]:
    row = chunk.model_dump(mode="json")
    row["parent_chunk_ids"] = row["parent_chunk_ids"]
    return row


def _source_row(source: ChunkSource) -> dict[str, object]:
    return source.model_dump(mode="json")


def _embedding_row(embedding: ChunkEmbedding) -> dict[str, object]:
    row = embedding.model_dump(mode="json")
    row["vector"] = row["vector"]
    return row


def _json_list(value: object) -> str:
    import json

    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False)


def _write_parquet_atomically(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        frame.to_parquet(temporary_path, index=False)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
