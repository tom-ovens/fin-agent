"""Read-only service that adapts the existing retrieval package to the demo API."""

import hashlib
import json
import os
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import url2pathname

import pandas as pd

from finagent.api.models import (
    Alias,
    ChunkDetail,
    HealthResponse,
    SearchMode,
    SearchResponse,
    SearchResult,
    TickerSummary,
)
from finagent.retrieval.embeddings import (
    QUERY_EMBEDDING_LOCK,
    SMALL_MODEL,
    EmbeddingCache,
    OpenAIEmbeddingProvider,
)
from finagent.retrieval.search import (
    bm25_search,
    dense_search,
    multi_query_fusion,
    prefilter_chunks,
    reciprocal_rank_fusion,
)
from finagent.retrieval.storage import read_chunk_embeddings, read_retrieval_chunks
from finagent.universe import load_universe


class RetrievalService:
    def __init__(
        self,
        *,
        root: Path,
        chunks: pd.DataFrame | None = None,
        embeddings: pd.DataFrame | None = None,
    ) -> None:
        self.root = root
        self.chunks_path = root / "data/parquet/retrieval_chunks.parquet"
        self.sources_path = root / "data/parquet/chunk_sources.parquet"
        self.embeddings_path = root / "data/parquet/chunk_embeddings.parquet"
        self.filing_metadata_path = root / "data/parquet/filings.parquet"
        self.news_metadata_path = root / "data/parquet/news.parquet"

        self.chunks = (
            chunks
            if chunks is not None
            else (
                read_retrieval_chunks(self.chunks_path)
                if self.chunks_path.is_file()
                else pd.DataFrame()
            )
        )
        self.sources = (
            pd.read_parquet(self.sources_path) if self.sources_path.is_file() else pd.DataFrame()
        )
        self.embeddings = (
            embeddings
            if embeddings is not None
            else (
                read_chunk_embeddings(self.embeddings_path)
                if self.embeddings_path.is_file()
                else pd.DataFrame()
            )
        )
        self.filings = (
            pd.read_parquet(self.filing_metadata_path)
            if self.filing_metadata_path.is_file()
            else pd.DataFrame()
        )
        self.news_titles: dict[str, str] = {}
        if self.news_metadata_path.is_file():
            news = pd.read_parquet(self.news_metadata_path)
            if not news.empty and {"uuid", "title"}.issubset(news.columns):
                self.news_titles = {
                    str(row.uuid): str(row.title).strip()
                    for row in news.itertuples(index=False)
                    if _string(row.title)
                }
        self.stocks = {stock.ticker: stock for stock in load_universe()}
        self._parent_rows: dict[str, list[object]] | None = None
        self._hash_rows: dict[str, list[object]] | None = None
        self.last_multi_query_diagnostics: list[str] = []

    def multi_query_search(
        self,
        *,
        queries: list[str],
        ticker: str,
        as_of: date | None,
        limit: int,
    ) -> tuple[list[dict[str, object]], str, list[str]]:
        """Fuse deterministic query variants with BM25 and cached dense vectors."""
        selected = prefilter_chunks(
            self.chunks,
            ticker=ticker,
            as_of=as_of,
        )
        bm25_rankings = [
            bm25_search(selected, query, limit=limit) for query in queries if selected is not None
        ]
        bm25_fused = multi_query_fusion(bm25_rankings, k=60, limit=limit)

        if not os.environ.get("OPENAI_API_KEY"):
            diagnostics = ["Dense vectors skipped because OPENAI_API_KEY is missing."]
            self.last_multi_query_diagnostics = diagnostics
            return bm25_fused, "bm25", diagnostics
        ticker_has_vectors = False
        if not self.embeddings.empty:
            vector_hashes = set(self.embeddings["chunk_content_hash"].dropna().astype(str))
            ticker_rows = self.chunks.loc[
                self.chunks["chunk_content_hash"].astype(str).isin(vector_hashes)
            ]
            ticker_has_vectors = ticker in set(ticker_rows["ticker"].dropna().astype(str))
        if not ticker_has_vectors:
            diagnostics = [f"No cached vectors cover ticker {ticker}; dense fusion skipped."]
            self.last_multi_query_diagnostics = diagnostics
            return bm25_fused, "bm25", diagnostics

        dense_rankings: list[list[dict[str, object]]] = []
        embeddings = self.embeddings.loc[self.embeddings["model_id"].eq(SMALL_MODEL)]
        for query in queries:
            query_vector = self._get_cached_or_new_query_vector(query)
            if query_vector is None:
                continue
            dense_rankings.append(dense_search(selected, embeddings, query_vector, limit=limit))
        if not dense_rankings:
            diagnostics = ["Dense query embeddings could not be obtained; BM25 fusion used."]
            self.last_multi_query_diagnostics = diagnostics
            return bm25_fused, "bm25", diagnostics
        bm25_dense_rankings = bm25_rankings + dense_rankings
        fused = multi_query_fusion(bm25_dense_rankings, k=60, limit=limit)
        diagnostics = [
            f"Multi-query hybrid used {len(queries)} query variants.",
        ]
        self.last_multi_query_diagnostics = diagnostics
        return fused, "multi_query_hybrid", diagnostics

    def health(self) -> HealthResponse:
        return HealthResponse(
            status="ok",
            chunk_count=len(self.chunks),
            ticker_count=len(set(self.chunks["ticker"].dropna().astype(str)))
            if not self.chunks.empty
            else 0,
            vectorized_passages=len(
                set(self.embeddings["chunk_content_hash"].astype(str))
                & set(self.chunks["chunk_content_hash"].astype(str))
            )
            if not self.embeddings.empty and not self.chunks.empty
            else 0,
        )

    def tickers(self) -> list[TickerSummary]:
        summaries: list[TickerSummary] = []
        if self.chunks.empty:
            return summaries
        universe_names = {ticker: stock.name for ticker, stock in self.stocks.items()}
        for ticker in sorted(self.chunks["ticker"].dropna().astype(str).unique()):
            selected = self.chunks.loc[self.chunks["ticker"].astype(str).eq(ticker)]
            doc_types = sorted(selected["doc_type"].dropna().astype(str).unique())
            source_records = set()
            if not self.sources.empty:
                source_records = set(
                    self.sources.loc[
                        self.sources["ticker"].astype(str).eq(ticker),
                        "source_record_id",
                    ]
                    .dropna()
                    .astype(str)
                )
            summaries.append(
                TickerSummary(
                    ticker=ticker,
                    company_name=universe_names.get(ticker),
                    document_count=len(source_records),
                    passage_count=len(selected),
                    document_types=doc_types,
                )
            )
        return summaries

    def vector_status(self) -> tuple[int, int]:
        if self.embeddings.empty or self.chunks.empty:
            return 0, 0
        chunk_hashes = set(self.chunks["chunk_content_hash"].astype(str))
        vector_hashes = set(self.embeddings["chunk_content_hash"].astype(str))
        covered_hashes = chunk_hashes & vector_hashes
        passages = int(self.chunks["chunk_content_hash"].astype(str).isin(covered_hashes).sum())
        tickers = set(
            self.chunks.loc[
                self.chunks["chunk_content_hash"].astype(str).isin(covered_hashes),
                "ticker",
            ]
            .dropna()
            .astype(str)
        )
        return len(tickers), passages

    def search(
        self,
        *,
        query: str,
        ticker: str,
        doc_type: str | None,
        as_of: date | None,
        mode: SearchMode,
        k: int,
    ) -> SearchResponse:
        ticker = ticker.strip().upper()
        requested_mode = mode
        warnings: list[str] = []
        selected = prefilter_chunks(self.chunks, doc_type=doc_type, as_of=as_of)
        alias_ids: set[str] = set()
        if not self.sources.empty:
            aliases = self.sources.loc[self.sources["ticker"].astype(str).str.upper().eq(ticker)]
            if as_of is not None:
                from finagent.retrieval.search import parse_as_of

                published = pd.to_datetime(aliases["published_at"], utc=True, errors="coerce")
                aliases = aliases.loc[published.le(pd.Timestamp(parse_as_of(as_of)))]
            alias_ids = set(aliases["chunk_id"].astype(str))
        selected = selected.loc[
            selected["ticker"].astype(str).str.upper().eq(ticker)
            | selected["chunk_id"].astype(str).isin(alias_ids)
        ]

        bm25_results = bm25_search(selected, query, limit=k)
        if mode == "bm25":
            ranked = bm25_results
        else:
            vectorized_tickers, vectorized_passages = self.vector_status()
            ticker_has_vectors = (
                ticker
                in set(
                    self.chunks.loc[
                        self.chunks["chunk_content_hash"]
                        .astype(str)
                        .isin(set(self.embeddings["chunk_content_hash"].astype(str))),
                        "ticker",
                    ]
                    .dropna()
                    .astype(str)
                )
                if not self.embeddings.empty
                else False
            )
            if not os.environ.get("OPENAI_API_KEY"):
                mode = "bm25"
                warnings.append(
                    "Dense vectors are not available for this query because OPENAI_API_KEY is missing; fallback to BM25."
                )
                ranked = bm25_results
            elif not ticker_has_vectors:
                mode = "bm25"
                warnings.append(f"No cached vectors cover ticker {ticker}; fallback to BM25.")
                ranked = bm25_results
            else:
                query_vector = self._get_cached_or_new_query_vector(query)
                if query_vector is None:
                    mode = "bm25"
                    warnings.append("The query embedding could not be obtained; fallback to BM25.")
                    ranked = bm25_results
                else:
                    embeddings = self.embeddings.loc[self.embeddings["model_id"].eq(SMALL_MODEL)]
                    dense_results = dense_search(
                        selected,
                        embeddings,
                        query_vector,
                        limit=k,
                    )
                    ranked = (
                        dense_results
                        if requested_mode == "dense"
                        else reciprocal_rank_fusion(
                            bm25_results,
                            dense_results,
                            k=60,
                            limit=k,
                        )
                    )

        vectorized_tickers, vectorized_passages = self.vector_status()
        collapsed = self._collapse_exact_duplicates(ranked)
        results = [self._to_search_result(result) for result in collapsed[:k]]
        return SearchResponse(
            query=query,
            ticker=ticker,
            mode=mode,
            requested_mode=requested_mode,
            warnings=warnings,
            vectorized_tickers=vectorized_tickers,
            vectorized_passages=vectorized_passages,
            results=results,
        )

    def chunk_detail(self, chunk_id: str) -> ChunkDetail | None:
        rows = (
            self.chunks.loc[self.chunks["chunk_id"].astype(str).eq(chunk_id)]
            if not self.chunks.empty
            else pd.DataFrame()
        )
        if rows.empty:
            rows = self._rows_for_doc_id(chunk_id)
        if rows.empty:
            return None
        row = rows.iloc[0]
        doc_id = chunk_id
        return ChunkDetail(
            chunk_id=str(row["chunk_id"]),
            doc_id=doc_id,
            ticker=_string(row["ticker"]) or "",
            doc_type=_string(row["doc_type"]) or "",
            source_type=_string(row["source_type"]) or "",
            title=self._title_for(row),
            published_at=_datetime(row["published_at"]),
            page_number=_int(row["page_number"]),
            section=_string(row["page_label"]) or _string(row["source_locator"]),
            language=_string(row["language"]) or "unknown",
            text=str(row["text"]),
            source_url=_string(row["source_url"]) or "",
            source_link=self._source_link(row),
            also_in=self._aliases_for_row(row),
        )

    def local_source_path(self, chunk_id: str) -> Path | None:
        if self.chunks.empty:
            return None
        rows = self.chunks.loc[self.chunks["chunk_id"].astype(str).eq(chunk_id)]
        if rows.empty:
            return None
        source_url = _string(rows.iloc[0]["source_url"])
        if not source_url:
            return None
        parsed = urlsplit(source_url)
        if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
            return None
        path = Path(url2pathname(parsed.path)).resolve()
        filings_dir = (self.root / "data" / "raw" / "filings").resolve()
        if (
            not path.is_relative_to(filings_dir)
            or path.suffix.lower() not in {".pdf", ".zip", ".xbri"}
            or not path.is_file()
        ):
            return None
        return path

    def _get_cached_or_new_query_vector(self, query: str) -> list[float] | None:
        with QUERY_EMBEDDING_LOCK:
            cache = EmbeddingCache(self.root / "data/cache/embeddings")
            try:
                query_hash = hashlib.sha256(query.strip().encode("utf-8")).hexdigest()
                vector = cache.get(SMALL_MODEL, query_hash)
                if vector is not None:
                    return vector
                provider = OpenAIEmbeddingProvider()
                vectors, prompt_tokens = provider.embed(SMALL_MODEL, [query])
                if not vectors:
                    return None
                vector = vectors[0]
                cache.put(SMALL_MODEL, query_hash, vector)
                cache.record_usage(SMALL_MODEL, prompt_tokens)
                cache.commit()
                return vector
            except RuntimeError:
                return None
            finally:
                cache.close()

    def _collapse_exact_duplicates(
        self,
        ranked: list[dict[str, object]],
    ) -> list[dict[str, object]]:
        collapsed: list[dict[str, object]] = []
        seen: set[str] = set()
        for result in ranked:
            rows = self._rows_for_result(result)
            if rows.empty:
                continue
            hash_value = str(rows.iloc[0]["chunk_content_hash"])
            if hash_value in seen:
                continue
            seen.add(hash_value)
            collapsed.append(result)
        return collapsed

    def _rows_for_result(self, result: dict[str, object]) -> pd.DataFrame:
        chunk_id = _string(result.get("chunk_id"))
        if chunk_id and not self.chunks.empty:
            rows = self.chunks.loc[self.chunks["chunk_id"].astype(str).eq(chunk_id)]
            if not rows.empty:
                return rows
        return self._rows_for_doc_id(str(result["doc_id"]))

    def _rows_for_doc_id(self, doc_id: str) -> pd.DataFrame:
        if self.chunks.empty:
            return pd.DataFrame()
        self._ensure_row_indexes()
        assert self._parent_rows is not None
        return self.chunks.loc[self._parent_rows.get(doc_id, [])]

    def _ensure_row_indexes(self) -> None:
        if self._parent_rows is not None:
            return
        parent_rows: dict[str, list[object]] = {}
        hash_rows: dict[str, list[object]] = {}
        for index, parents, content_hash in zip(
            self.chunks.index,
            self.chunks["parent_chunk_ids"],
            self.chunks["chunk_content_hash"],
            strict=True,
        ):
            for parent in _parse_parents(parents):
                parent_rows.setdefault(parent, []).append(index)
            hash_rows.setdefault(str(content_hash), []).append(index)
        self._hash_rows = hash_rows
        self._parent_rows = parent_rows

    def _aliases_for_row(self, row: object) -> list[Alias]:
        aliases: dict[tuple[str, str], Alias] = {}
        hash_value = str(row["chunk_content_hash"])
        self._ensure_row_indexes()
        assert self._hash_rows is not None
        hash_rows = self.chunks.loc[self._hash_rows.get(hash_value, [])]
        source_rows = (
            self.sources.loc[self.sources["chunk_id"].isin(hash_rows["chunk_id"])]
            if not self.sources.empty
            else pd.DataFrame()
        )
        indexed_source_ids = (
            set(source_rows["source_record_id"].dropna().astype(str))
            if not source_rows.empty
            else set()
        )
        for hash_row in hash_rows.itertuples(index=False):
            parent_ids = _parse_parents(hash_row.parent_chunk_ids)
            for parent_id in parent_ids:
                filing_id = parent_id.split("#p", 1)[0]
                if filing_id in indexed_source_ids:
                    continue
                source_url = _string(hash_row.source_url) or ""
                key = (filing_id, source_url)
                aliases[key] = Alias(filing_id=filing_id, source_url=source_url)
        if not source_rows.empty:
            for source_row in source_rows.itertuples(index=False):
                filing_id = _string(source_row.source_record_id)
                source_url = _string(source_row.source_url) or ""
                if filing_id:
                    aliases[(filing_id, source_url)] = Alias(
                        filing_id=filing_id, source_url=source_url
                    )
        if not aliases:
            filing_id = str(row["source_locator"]).split("#", 1)[0]
            aliases[(filing_id, str(row["source_url"]))] = Alias(
                filing_id=filing_id,
                source_url=str(row["source_url"]),
            )
        return list(aliases.values())

    def _title_for(self, row: object) -> str | None:
        source_locator = (
            _string(row["source_locator"])
            if isinstance(row, dict)
            else _string(getattr(row, "source_locator", None))
        )
        if source_locator.startswith("news:"):
            news_uuid = source_locator.split(":", 2)[1]
            news_title = self.news_titles.get(news_uuid)
            if news_title:
                return news_title
        if not self.filings.empty:
            filing_id = str(row["source_locator"]).split("#", 1)[0]
            match = self.filings.loc[self.filings["filing_id"].astype(str).eq(filing_id)]
            if not match.empty:
                title = _string(match.iloc[0]["title"])
                if title:
                    return title
        source = _string(row["source_url"]) or ""
        if source:
            return source.rsplit("/", 1)[-1].split("?")[0]
        return None

    def _source_link(self, row: object) -> str:
        source_url = _string(row["source_url"]) or ""
        if urlsplit(source_url).scheme == "file":
            source_link = f"/chunks/{quote(str(row['chunk_id']), safe='')}/source"
        else:
            source_link = source_url
        page = _int(row["page_number"])
        if page is not None and source_url.lower().split("?")[0].endswith(".pdf"):
            return f"{source_link}#page={page}"
        return source_link

    def _to_search_result(self, result: dict[str, object]) -> SearchResult:
        doc_id = str(result["doc_id"])
        rows = self._rows_for_result(result)
        if rows.empty:
            row = result
        else:
            row = rows.iloc[0]
        parent_row = dict(row) if isinstance(row, dict) else row
        chunk_id = str(
            parent_row["chunk_id"]
            if "chunk_id" in parent_row
            else result.get("chunk_id", result["doc_id"])
        )
        aliases = self._aliases_for_row(row)
        text = str(row["text"] if "text" in row else result["text"])
        return SearchResult(
            chunk_id=chunk_id,
            doc_id=doc_id,
            ticker=_string(row["ticker"]) or "",
            doc_type=_string(row["doc_type"]) or "",
            source_type=_string(row["source_type"]) or "",
            title=self._title_for(row),
            published_at=_datetime(row["published_at"]),
            page_number=_int(row["page_number"]),
            section=_string(row["page_label"]) or _string(row["source_locator"]),
            language=_string(row["language"]) or "unknown",
            score=float(result["score"]),
            bm25_rank=_int(result.get("bm25_rank")),
            dense_rank=_int(result.get("dense_rank")),
            snippet=text[:400],
            has_full_text=bool(text),
            source_url=_string(row["source_url"]) or "",
            source_link=self._source_link(row),
            also_in=[alias for alias in aliases if alias.filing_id != doc_id.split("#p", 1)[0]],
        )


def _parse_parents(value: object) -> list[str]:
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


def _string(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _int(value: object) -> int | None:
    if value is None or pd.isna(value):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _datetime(value: object):
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "to_pydatetime"):
        return value.to_pydatetime()
    if isinstance(value, str):
        try:
            return pd.Timestamp(value).to_pydatetime()
        except (TypeError, ValueError):
            return None
    return None
