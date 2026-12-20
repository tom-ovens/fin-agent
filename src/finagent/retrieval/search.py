"""DuckDB-filtered BM25, dense brute-force and hybrid retrieval."""

import json
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd


def parse_as_of(as_of: date) -> datetime:
    """Return the inclusive end of one Europe/Paris calendar day."""

    paris = ZoneInfo("Europe/Paris")
    next_start = datetime.combine(as_of + timedelta(days=1), datetime.min.time(), tzinfo=paris)
    return next_start - timedelta(microseconds=1)


def prefilter_chunks(
    chunks: pd.DataFrame,
    *,
    ticker: str | None = None,
    doc_type: str | None = None,
    as_of: date | None = None,
    include_untagged: bool = False,
) -> pd.DataFrame:
    selected = chunks.copy()
    if ticker:
        ticker = ticker.strip().upper()
        if include_untagged:
            selected = selected.loc[
                selected["ticker"].isna() | selected["ticker"].astype(str).str.upper().eq(ticker)
            ]
        else:
            selected = selected.loc[selected["ticker"].astype(str).str.upper().eq(ticker)]
    if doc_type:
        selected = selected.loc[
            selected["doc_type"].astype(str).str.lower().eq(doc_type.strip().lower())
        ]
    if as_of:
        cutoff = pd.Timestamp(parse_as_of(as_of).astimezone(ZoneInfo("Europe/Paris")))
        published = pd.to_datetime(selected["published_at"], utc=True, errors="coerce")
        published_paris = published.dt.tz_convert("Europe/Paris")
        selected = selected.loc[published.notna() & published_paris.le(cutoff)]
    return selected


def bm25_search(chunks: pd.DataFrame, query: str, limit: int = 10) -> list[dict[str, object]]:
    documents = [Counter(_tokens(text)) for text in chunks["text"].fillna("").astype(str)]
    lengths = [sum(document.values()) for document in documents]
    average_length = sum(lengths) / len(lengths) if lengths else 1.0
    document_frequency = Counter(word for document in documents for word in document)
    count = len(documents)
    idf = {
        word: math.log(1 + (count - frequency + 0.5) / (frequency + 0.5))
        for word, frequency in document_frequency.items()
    }
    query_terms = set(_tokens(query))
    scores: list[tuple[float, int]] = []
    for index, document in enumerate(documents):
        score = 0.0
        for word in query_terms:
            frequency = document[word]
            if frequency:
                score += idf.get(word, 0.0) * (
                    frequency
                    * 2.5
                    / (frequency + 1.5 * (1 - 0.75 + 0.75 * lengths[index] / average_length))
                )
        if score:
            scores.append((score, index))
    scores.sort(key=lambda item: (-item[0], int(chunks.index[item[1]])))
    return _aggregate(scores, chunks, limit, "bm25")


def dense_search(
    chunks: pd.DataFrame,
    embeddings: pd.DataFrame,
    query_vector: list[float],
    limit: int = 10,
) -> list[dict[str, object]]:
    embedding_by_hash = {
        row.chunk_content_hash: np.asarray(row.vector, dtype=np.float32)
        for row in embeddings.itertuples(index=False)
    }
    query = np.asarray(query_vector, dtype=np.float32)
    query_norm = np.linalg.norm(query)
    if query_norm == 0:
        raise ValueError("Dense query embedding is zero")

    scores: list[tuple[float, int]] = []
    for index, row in enumerate(chunks.itertuples(index=False)):
        vector = embedding_by_hash.get(row.chunk_content_hash)
        if vector is None:
            continue
        norm = np.linalg.norm(vector)
        if norm:
            scores.append((float(np.dot(vector, query) / (norm * query_norm)), index))
    scores.sort(key=lambda item: (-item[0], int(chunks.index[item[1]])))
    return _aggregate(scores, chunks, limit, "dense")


def period_rerank(
    ranking: list[dict[str, object]],
    question: str,
    reporting_period: str | None,
    *,
    limit: int,
) -> list[dict[str, object]]:
    """Reorder candidates by exact reporting-period and target-year evidence."""
    if not reporting_period:
        return ranking[:limit]

    period = unicodedata.normalize("NFKD", reporting_period.casefold())
    period = "".join(char for char in period if not unicodedata.combining(char))
    year_match = re.search(r"20\d{2}", period)
    target_year = year_match.group() if year_match else ""
    period_tokens = set(re.findall(r"[a-z0-9]+", period))

    reranked: list[tuple[float, int, dict[str, object]]] = []
    for original_rank, item in enumerate(ranking, start=1):
        text = unicodedata.normalize("NFKD", str(item.get("text") or "").casefold())
        text = "".join(char for char in text if not unicodedata.combining(char))
        text_tokens = set(re.findall(r"[a-z0-9]+", text))
        score = float(item.get("score") or 0.0)

        if target_year:
            if target_year in text:
                score += 40.0
            else:
                wrong_years = re.findall(r"20\d{2}", text)
                if wrong_years and all(value != target_year for value in wrong_years):
                    score -= 12.0

        overlap = len(period_tokens & text_tokens)
        score += overlap * 8.0
        reranked.append((score, original_rank, item))

    reranked.sort(key=lambda value: (-value[0], value[1]))
    result = []
    for score, original_rank, item in reranked[:limit]:
        result.append(
            {
                **item,
                "score": score,
                "mode": "period_rerank",
                "original_rank": original_rank,
            }
        )
    return result


def reciprocal_rank_fusion(
    bm25_results: list[dict[str, object]],
    dense_results: list[dict[str, object]],
    *,
    k: int = 60,
    limit: int = 10,
) -> list[dict[str, object]]:
    ranks: dict[str, dict[str, int]] = defaultdict(dict)
    details: dict[str, dict[str, object]] = {}
    for variant, results in (("bm25", bm25_results), ("dense", dense_results)):
        for rank, result in enumerate(results, start=1):
            parent_id = str(result["doc_id"])
            ranks[parent_id][variant] = rank
            details.setdefault(parent_id, result)

    fused: list[tuple[float, str]] = []
    for parent_id, path_ranks in ranks.items():
        score = sum(1.0 / (k + rank) for rank in path_ranks.values())
        fused.append((score, parent_id))
    fused.sort(key=lambda item: (-item[0], item[1]))
    return [
        {
            **details[parent_id],
            "score": score,
            "mode": "hybrid",
            "bm25_rank": ranks[parent_id].get("bm25"),
            "dense_rank": ranks[parent_id].get("dense"),
        }
        for score, parent_id in fused[:limit]
    ]


def multi_query_fusion(
    rankings: list[list[dict[str, object]]],
    *,
    k: int = 60,
    limit: int = 10,
) -> list[dict[str, object]]:
    """Fuse several rankings with reciprocal rank fusion and deduplicate parents."""
    ranks: dict[str, dict[str, int]] = defaultdict(dict)
    details: dict[str, dict[str, object]] = {}
    for query_index, results in enumerate(rankings):
        path = f"query:{query_index}"
        for rank, result in enumerate(results, start=1):
            parent_id = str(result["doc_id"])
            ranks[parent_id][path] = rank
            details.setdefault(parent_id, result)
    fused = [
        (
            sum(1.0 / (k + rank) for rank in path_ranks.values()),
            parent_id,
        )
        for parent_id, path_ranks in ranks.items()
    ]
    fused.sort(key=lambda item: (-item[0], item[1]))
    return [
        {
            **details[parent_id],
            "score": score,
            "mode": "multi_query_hybrid",
            "query_matches": len(ranks[parent_id]),
        }
        for score, parent_id in fused[:limit]
    ]


def _aggregate(
    scores: list[tuple[float, int]],
    chunks: pd.DataFrame,
    limit: int,
    mode: str,
) -> list[dict[str, object]]:
    grouped: dict[str, dict[str, object]] = {}
    for score, index in scores:
        row = chunks.iloc[index]
        parent_ids = _parse_json_list(row["parent_chunk_ids"])
        for parent_id in parent_ids:
            existing = grouped.get(parent_id)
            if existing is None or score > float(existing["score"]):
                grouped[parent_id] = {
                    "doc_id": parent_id,
                    "chunk_id": row["chunk_id"],
                    "source_type": row["source_type"],
                    "ticker": row["ticker"],
                    "doc_type": row["doc_type"],
                    "published_at": row["published_at"],
                    "language": row["language"],
                    "page_number": row["page_number"],
                    "source_url": row["source_url"],
                    "source_locator": row["source_locator"],
                    "text": row["text"],
                    "score": score,
                    "mode": mode,
                }
    return sorted(
        grouped.values(),
        key=lambda item: (-float(item["score"]), str(item["doc_id"])),
    )[:limit]


def _parse_json_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, tuple):
        return [str(item) for item in value]
    if hasattr(value, "tolist"):
        converted = value.tolist()
        if isinstance(converted, list):
            return [str(item) for item in converted]
    if isinstance(value, str):
        try:
            converted = json.loads(value)
            if isinstance(converted, list):
                return [str(item) for item in converted]
        except json.JSONDecodeError:
            pass
    return []


def _tokens(text: str) -> list[str]:
    normalized = unicodedata.normalize("NFKD", str(text).casefold())
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.findall(r"[a-z0-9]+", ascii_text)
