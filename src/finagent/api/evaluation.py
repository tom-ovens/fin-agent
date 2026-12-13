"""Append-only evaluation reviews and live retrieval comparisons."""

import hashlib
import json
import os
import threading
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from finagent.api.eval_models import (
    EvaluationResult,
    MetricsResponse,
    MetricValues,
    NewQuestion,
    QuestionDetail,
    QuestionsResponse,
    QuestionSummary,
    Variant,
    VariantMetrics,
    VariantResult,
    Verdict,
    VerdictInput,
)
from finagent.api.service import RetrievalService, _int, _string
from finagent.retrieval.embeddings import (
    LARGE_MODEL,
    QUERY_EMBEDDING_LOCK,
    SMALL_MODEL,
    EmbeddingCache,
    OpenAIEmbeddingProvider,
)
from finagent.retrieval.search import (
    bm25_search,
    dense_search,
    prefilter_chunks,
    reciprocal_rank_fusion,
)

_APPEND_LOCK = threading.Lock()


def _read_jsonl(path: Path) -> list[dict]:
    with _APPEND_LOCK:
        if not path.exists():
            return []
        lines = path.read_text(encoding="utf-8").splitlines()
    records = []
    for line_number, line in enumerate(lines, start=1):
        if line.strip():
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON in {path.name} at line {line_number}") from exc
            if not isinstance(record, dict):
                raise ValueError(f"Expected an object in {path.name} at line {line_number}")
            records.append(record)
    return records


def _append_jsonl(path: Path, record: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
    with _APPEND_LOCK:
        if path.exists() and path.stat().st_size:
            with path.open("rb") as file:
                file.seek(-1, os.SEEK_END)
                if file.read(1) != b"\n":
                    raise ValueError(f"{path.name} does not end with a newline")
        with path.open("a", encoding="utf-8", newline="\n") as file:
            file.write(line)


def _metric_values(values: list[tuple[float, float, float, float]]) -> MetricValues:
    n = len(values)
    return MetricValues(
        n=n,
        hit1=sum(value[0] for value in values) / n if n else None,
        recall5=sum(value[1] for value in values) / n if n else None,
        recall10=sum(value[2] for value in values) / n if n else None,
        mrr=sum(value[3] for value in values) / n if n else None,
    )


def score_ranking(
    gold_ids: list[str], results: list[EvaluationResult]
) -> tuple[float, float, float, float]:
    """Score only explicit gold IDs, including manually accepted extras."""
    gold = set(gold_ids)
    if not gold:
        raise ValueError("Cannot score a question without gold IDs")
    matched: set[str] = set()
    matches: list[set[str]] = []
    for result in results[:10]:
        matches.append(gold & {result.doc_id, result.chunk_id})
    for item in matches[:5]:
        matched.update(item)
    recall5 = len(matched) / len(gold)
    for item in matches[5:10]:
        matched.update(item)
    first = next((rank for rank, item in enumerate(matches, start=1) if item), None)
    return (
        float(bool(matches) and bool(matches[0])),
        recall5,
        len(matched) / len(gold),
        1 / first if first else 0.0,
    )


class EvaluationService:
    def __init__(self, retrieval: RetrievalService) -> None:
        self.retrieval = retrieval
        self.directory = retrieval.root / "data" / "eval"

    def questions(self) -> list[QuestionSummary]:
        pilot = self.directory / "pilot_questions.jsonl"
        if not pilot.is_file():
            raise FileNotFoundError(f"Pilot questions not found: {pilot}")
        records = _read_jsonl(pilot)
        records.extend(_read_jsonl(self.directory / "user_questions.jsonl"))
        verdicts: dict[str, Verdict] = {}
        gold_verdicts: dict[str, Verdict] = {}
        for record in _read_jsonl(self.directory / "review_verdicts.jsonl"):
            verdict = Verdict.model_validate(record)
            verdicts[verdict.question_id] = verdict
            if (
                verdict.verdict not in ("question unclear", "system failure")
                or verdict.accepted_extra_gold_ids
                or verdict.rejected_gold_ids
            ):
                gold_verdicts[verdict.question_id] = verdict
        questions = []
        seen: set[str] = set()
        for record in records:
            question_id = str(record["id"])
            if question_id in seen:
                raise ValueError(f"Duplicate evaluation question ID: {question_id}")
            seen.add(question_id)
            original = list(dict.fromkeys(record["gold_chunk_ids"]))
            verdict = verdicts.get(question_id)
            gold_verdict = gold_verdicts.get(question_id)
            rejected = set(gold_verdict.rejected_gold_ids) if gold_verdict else set()
            extras = gold_verdict.accepted_extra_gold_ids if gold_verdict else []
            gold = [item for item in dict.fromkeys(original + extras) if item not in rejected]
            questions.append(
                QuestionSummary(
                    id=question_id,
                    question=record["question"],
                    ticker=record["ticker"],
                    type=record["type"],
                    language=record["language"],
                    doc_type=record.get("doc_type"),
                    as_of_date=record.get("as_of_date"),
                    answerable=bool(record.get("answerable", original)) or bool(gold),
                    original_gold_ids=original,
                    gold_chunk_ids=gold,
                    reviewed=bool(verdict) or bool(record.get("reviewed", False)),
                    latest_verdict=verdict,
                )
            )
        return questions

    def get_question(self, question_id: str) -> QuestionSummary | None:
        return next((question for question in self.questions() if question.id == question_id), None)

    def save_question(self, new: NewQuestion) -> QuestionSummary:
        self._validate_gold_ids(new.gold_chunk_ids)
        question_id = f"usr-{uuid4().hex}"
        record = {"id": question_id, **new.model_dump(mode="json"), "reviewed": False}
        _append_jsonl(self.directory / "user_questions.jsonl", record)
        result = self.get_question(question_id)
        assert result is not None
        return result

    def save_verdict(self, data: VerdictInput) -> Verdict:
        question = self.get_question(data.question_id)
        if question is None:
            raise KeyError(data.question_id)
        if (
            data.verdict not in ("question unclear", "system failure")
            or data.accepted_extra_gold_ids
            or data.rejected_gold_ids
        ):
            raise ValueError("Only question-level flags may be saved as verdicts")
        verdict = Verdict(**data.model_dump(), timestamp=datetime.now(UTC))
        _append_jsonl(self.directory / "review_verdicts.jsonl", verdict.model_dump(mode="json"))
        return verdict

    def _validate_gold_ids(self, gold_ids: list[str]) -> None:
        for gold_id in gold_ids:
            if self.retrieval.chunk_detail(gold_id) is None:
                raise ValueError(f"Unknown gold passage ID: {gold_id}")

    def list_questions(
        self,
        *,
        reviewed: bool | None,
        empty_gold: bool | None,
        question_type: str | None,
        language: str | None,
        failing: bool,
        variant: Variant,
    ) -> QuestionsResponse:
        all_questions = self.questions()
        selected = [
            question
            for question in all_questions
            if (reviewed is None or question.reviewed == reviewed)
            and (empty_gold is None or (not question.gold_chunk_ids) == empty_gold)
            and (not question_type or question.type == question_type)
            and (not language or question.language == language)
        ]
        unavailable = []
        if failing:
            failures = []
            for question in selected:
                if not question.gold_chunk_ids:
                    continue
                result = self.run_variants(question, [variant], allow_paid=False)[0]
                if not result.available:
                    unavailable.append(question.id)
                elif not result.results or not result.results[0].gold_hit:
                    failures.append(question)
            selected = failures
        return QuestionsResponse(
            questions=selected,
            total=len(all_questions),
            reviewed=sum(question.reviewed for question in all_questions),
            unavailable_for_filter=unavailable,
        )

    def detail(self, question: QuestionSummary, variants: list[Variant]) -> QuestionDetail:
        gold = []
        missing = []
        for gold_id in dict.fromkeys(question.original_gold_ids + question.gold_chunk_ids):
            rows = self.retrieval._rows_for_doc_id(gold_id)
            if not rows.empty:
                for chunk_id in rows["chunk_id"].astype(str).unique():
                    chunk = self.retrieval.chunk_detail(chunk_id)
                    if chunk is not None:
                        chunk.doc_id = gold_id
                        gold.append(chunk)
                continue
            chunk = self.retrieval.chunk_detail(gold_id)
            if chunk is not None:
                gold.append(chunk)
            else:
                missing.append(gold_id)
        return QuestionDetail(
            question=question,
            gold=gold,
            missing_gold_ids=missing,
            variants=self.run_variants(question, variants, allow_paid=True),
        )

    def _query_vector(
        self, model: str, query: str, *, allow_paid: bool
    ) -> tuple[list[float] | None, str | None]:
        content_hash = hashlib.sha256(query.strip().encode("utf-8")).hexdigest()
        with QUERY_EMBEDDING_LOCK:
            cache = EmbeddingCache(self.retrieval.root / "data" / "cache" / "embeddings")
            try:
                vector = cache.get(model, content_hash)
                if vector is not None:
                    return vector, None
                if not allow_paid:
                    return (
                        None,
                        "Query vector not cached; no paid calls are made for metrics or filters.",
                    )
                if not os.environ.get("OPENAI_API_KEY"):
                    return None, "Query vector not cached and OPENAI_API_KEY is missing."
                provider = OpenAIEmbeddingProvider()
                vectors, tokens = provider.embed(model, [query])
                if len(vectors) != 1:
                    raise RuntimeError("Embedding provider did not return one query vector")
                cache.put(model, content_hash, vectors[0])
                cache.record_usage(model, tokens)
                cache.commit()
                return vectors[0], None
            finally:
                cache.close()

    def run_variants(
        self,
        question: QuestionSummary,
        variants: list[Variant],
        *,
        allow_paid: bool,
        depth: int = 10,
    ) -> list[VariantResult]:
        if not variants:
            return []
        if self.retrieval.chunks.empty:
            return [
                VariantResult(
                    variant=variant,
                    filtered_chunks=0,
                    vectorized_chunks=None if variant == "bm25" else 0,
                    available=False,
                    warnings=["The retrieval index is empty."],
                )
                for variant in variants
            ]
        chunks = prefilter_chunks(
            self.retrieval.chunks,
            ticker=question.ticker,
            doc_type=question.doc_type,
            as_of=question.as_of_date,
            include_untagged=False,
        )
        bm25 = bm25_search(chunks, question.question, limit=depth)
        dense_by_model: dict[str, tuple[list[dict[str, object]] | None, int, str | None]] = {}
        responses = []
        proposals = {
            str(item)
            for record in _read_jsonl(self.directory / "gold_proposals.jsonl")
            if record.get("question_id") == question.id
            for item in record.get("proposed_gold_chunk_ids", [])
        }
        gold_hashes = set()
        gold_attachment_pages: set[tuple[str, int]] = set()
        for gold_id in question.gold_chunk_ids:
            rows = self.retrieval._rows_for_doc_id(gold_id)
            if rows.empty and not self.retrieval.chunks.empty:
                rows = self.retrieval.chunks.loc[self.retrieval.chunks["chunk_id"].eq(gold_id)]
            if not rows.empty:
                gold_hashes.update(rows["chunk_content_hash"].astype(str))
                for row in rows.itertuples(index=False):
                    attachment = _string(row.attachment_hash)
                    page = _int(row.page_number)
                    if attachment and page is not None:
                        gold_attachment_pages.add((attachment, page))

        for variant in variants:
            model = (
                None
                if variant == "bm25"
                else (LARGE_MODEL if variant.endswith("large") else SMALL_MODEL)
            )
            count = None
            warnings: list[str] = []
            available = True
            ranked = bm25
            if model:
                if model not in dense_by_model:
                    embeddings = self.retrieval.embeddings
                    model_vectors = (
                        embeddings.loc[embeddings["model_id"].eq(model)]
                        if not embeddings.empty
                        else embeddings
                    )
                    hashes = (
                        set(model_vectors["chunk_content_hash"].astype(str))
                        if not model_vectors.empty
                        else set()
                    )
                    count_for_model = int(
                        chunks["chunk_content_hash"].astype(str).isin(hashes).sum()
                    )
                    dense = None
                    warning = None
                    if not count_for_model:
                        warning = "No cached corpus vectors cover this filtered set."
                    else:
                        vector, warning = self._query_vector(
                            model, question.question, allow_paid=allow_paid
                        )
                        if vector is not None:
                            dense = dense_search(chunks, model_vectors, vector, limit=depth)
                    dense_by_model[model] = (dense, count_for_model, warning)
                dense, count, warning = dense_by_model[model]
                if count < len(chunks):
                    warnings.append(
                        f"Partial vector coverage: {count} of {len(chunks)} filtered chunks."
                    )
                if warning:
                    warnings.append(warning)
                if dense is None:
                    available = False
                    ranked = []
                elif variant.startswith("hybrid"):
                    ranked = reciprocal_rank_fusion(bm25, dense, k=60, limit=depth)
                else:
                    ranked = dense
            results = []
            for rank, item in enumerate(ranked, start=1):
                base = self.retrieval._to_search_result(item)
                if variant == "bm25":
                    base.bm25_rank = rank
                elif variant.startswith("dense"):
                    base.dense_rank = rank
                hit = bool({base.doc_id, base.chunk_id} & set(question.gold_chunk_ids))
                reason = None
                rows = self.retrieval._rows_for_result(item)
                if (
                    not hit
                    and not rows.empty
                    and str(rows.iloc[0]["chunk_content_hash"]) in gold_hashes
                ):
                    reason = "Same content hash as a gold passage; review before accepting."
                elif not hit and not rows.empty:
                    attachment = _string(rows.iloc[0]["attachment_hash"])
                    page = _int(rows.iloc[0]["page_number"])
                    if (
                        attachment
                        and page is not None
                        and (attachment, page) in gold_attachment_pages
                    ):
                        reason = (
                            "Same attachment and page as a gold passage; review before accepting."
                        )
                if (
                    not hit
                    and not reason
                    and (base.doc_id in proposals or base.chunk_id in proposals)
                ):
                    reason = "Unreviewed equivalent-gold proposal."
                results.append(
                    EvaluationResult(**base.model_dump(), gold_hit=hit, equivalent_reason=reason)
                )
            responses.append(
                VariantResult(
                    variant=variant,
                    model_id=model,
                    filtered_chunks=len(chunks),
                    vectorized_chunks=count,
                    available=available,
                    warnings=warnings,
                    results=results,
                )
            )
        return responses

    def metrics(self, variants: list[Variant]) -> MetricsResponse:
        questions = self.questions()
        values: dict[str, list[tuple[float, float, float, float]]] = defaultdict(list)
        by_type: dict[str, dict[str, list[tuple[float, float, float, float]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        by_language: dict[str, dict[str, list[tuple[float, float, float, float]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        unavailable: dict[str, list[str]] = defaultdict(list)
        missing_gold: dict[str, list[str]] = defaultdict(list)
        coverage: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for question in questions:
            if not question.answerable:
                continue
            if not question.gold_chunk_ids:
                for variant in variants:
                    missing_gold[variant].append(question.id)
                continue
            for result in self.run_variants(question, variants, allow_paid=False):
                coverage[result.variant][0] += result.filtered_chunks
                coverage[result.variant][1] += result.vectorized_chunks or 0
                if not result.available:
                    unavailable[result.variant].append(question.id)
                    continue
                metric = score_ranking(question.gold_chunk_ids, result.results)
                values[result.variant].append(metric)
                by_type[result.variant][question.type].append(metric)
                by_language[result.variant][question.language].append(metric)
        return MetricsResponse(
            variants=[
                VariantMetrics(
                    variant=variant,
                    overall=_metric_values(values[variant]),
                    by_type={key: _metric_values(items) for key, items in by_type[variant].items()},
                    by_language={
                        key: _metric_values(items) for key, items in by_language[variant].items()
                    },
                    unavailable_question_ids=unavailable[variant],
                    missing_gold_question_ids=missing_gold[variant],
                    filtered_chunks=coverage[variant][0],
                    vectorized_chunks=coverage[variant][1] if variant != "bm25" else None,
                )
                for variant in variants
            ]
        )
