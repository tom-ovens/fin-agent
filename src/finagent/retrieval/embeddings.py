"""Embedding provider interface and disk-backed OpenAI cache."""

import json
import os
import sqlite3
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Protocol

from finagent.retrieval.models import ChunkEmbedding

SMALL_MODEL = "text-embedding-3-small"
LARGE_MODEL = "text-embedding-3-large"
QUERY_EMBEDDING_LOCK = threading.Lock()


class EmbeddingProvider(Protocol):
    def embed(self, model_id: str, texts: list[str]) -> tuple[list[list[float]], int]:
        """Return vectors and API-reported prompt token usage."""


class OpenAIEmbeddingProvider:
    """OpenAI embeddings that read the credential only from the environment."""

    def __init__(self) -> None:
        if not os.environ.get("OPENAI_API_KEY"):
            raise RuntimeError("OPENAI_API_KEY is missing from the environment")

    def embed(self, model_id: str, texts: list[str]) -> tuple[list[list[float]], int]:
        if not texts:
            return [], 0
        request = urllib.request.Request(
            "https://api.openai.com/v1/embeddings",
            data=json.dumps({"model": model_id, "input": texts}).encode("utf-8"),
            headers={
                "Authorization": "Bearer " + os.environ["OPENAI_API_KEY"],
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                payload = json.load(response)
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"OpenAI embeddings returned HTTP {exc.code}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenAI embeddings connection failed: {exc.reason}") from exc

        rows = payload.get("data")
        if not isinstance(rows, list) or len(rows) != len(texts):
            raise RuntimeError("OpenAI embeddings returned an unexpected result size")
        vectors: list[list[float] | None] = [None] * len(texts)
        for item in rows:
            index = item.get("index")
            vector = item.get("embedding")
            if not isinstance(index, int) or not 0 <= index < len(texts):
                raise RuntimeError("OpenAI embeddings returned an invalid index")
            if not isinstance(vector, list) or not all(
                isinstance(value, (int, float)) for value in vector
            ):
                raise RuntimeError("OpenAI embeddings returned an invalid vector")
            vectors[index] = [float(value) for value in vector]
        if any(vector is None for vector in vectors):
            raise RuntimeError("OpenAI embeddings returned incomplete vectors")
        usage = payload.get("usage")
        prompt_tokens = usage.get("prompt_tokens") if isinstance(usage, dict) else None
        if not isinstance(prompt_tokens, int) or prompt_tokens < 0:
            raise RuntimeError("OpenAI embeddings returned invalid token usage")
        return [vector for vector in vectors if vector is not None], prompt_tokens


class EmbeddingCache:
    """SQLite cache keyed by model and exact chunk content hash."""

    def __init__(self, directory: Path) -> None:
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "embeddings.sqlite3"
        self.connection = sqlite3.connect(self.path)
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS vectors "
            "(model_id TEXT NOT NULL, chunk_content_hash TEXT NOT NULL, "
            "dimensions INTEGER NOT NULL, vector_json TEXT NOT NULL, "
            "PRIMARY KEY (model_id, chunk_content_hash))"
        )
        self.connection.execute(
            "CREATE TABLE IF NOT EXISTS usage "
            "(model_id TEXT NOT NULL, prompt_tokens INTEGER NOT NULL, "
            "completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def get(self, model_id: str, content_hash: str) -> list[float] | None:
        row = self.connection.execute(
            "SELECT vector_json FROM vectors WHERE model_id = ? AND chunk_content_hash = ?",
            (model_id, content_hash),
        ).fetchone()
        return json.loads(row[0]) if row else None

    def put(
        self,
        model_id: str,
        content_hash: str,
        vector: list[float],
    ) -> None:
        self.connection.execute(
            "INSERT OR REPLACE INTO vectors "
            "(model_id, chunk_content_hash, dimensions, vector_json) "
            "VALUES (?, ?, ?, ?)",
            (model_id, content_hash, len(vector), json.dumps(vector)),
        )

    def record_usage(self, model_id: str, prompt_tokens: int) -> None:
        self.connection.execute(
            "INSERT INTO usage (model_id, prompt_tokens) VALUES (?, ?)",
            (model_id, prompt_tokens),
        )

    def commit(self) -> None:
        self.connection.commit()

    def usage_totals(self) -> list[tuple[str, int, int]]:
        return list(
            self.connection.execute(
                "SELECT model_id, SUM(prompt_tokens), COUNT(*) FROM usage GROUP BY model_id"
            )
        )


def embed_uncached(
    chunks: list,
    model_id: str,
    provider: EmbeddingProvider,
    cache: EmbeddingCache,
    *,
    batch_size: int = 40,
) -> list[ChunkEmbedding]:
    """Embed uncached chunk texts and return Parquet-ready records."""

    unique: dict[str, str] = {}
    for chunk in chunks:
        unique.setdefault(chunk.chunk_content_hash, chunk.text)

    records: list[ChunkEmbedding] = []
    missing: list[tuple[str, str]] = []
    for content_hash, text in unique.items():
        cached = cache.get(model_id, content_hash)
        if cached is not None:
            records.append(
                ChunkEmbedding(
                    model_id=model_id,
                    chunk_content_hash=content_hash,
                    dimensions=len(cached),
                    vector=cached,
                )
            )
        else:
            missing.append((content_hash, text))

    for start in range(0, len(missing), batch_size):
        batch = missing[start : start + batch_size]
        vectors, prompt_tokens = provider.embed(model_id, [text for _, text in batch])
        if len(vectors) != len(batch):
            raise RuntimeError("Embedding provider returned the wrong number of vectors")
        cache.record_usage(model_id, prompt_tokens)
        for (content_hash, _), vector in zip(batch, vectors, strict=True):
            cache.put(model_id, content_hash, vector)
            records.append(
                ChunkEmbedding(
                    model_id=model_id,
                    chunk_content_hash=content_hash,
                    dimensions=len(vector),
                    vector=vector,
                )
            )
        cache.commit()

    cache.commit()
    return records
