"""Frozen retrieval pools and append-only relevance judgments."""

import hashlib
import math
import threading
from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from finagent.api.eval_models import QuestionSummary, Variant
from finagent.api.evaluation import EvaluationService, _append_jsonl, _read_jsonl
from finagent.api.models import Alias, ChunkDetail

Label = Literal["yes", "partial", "no", "wrong_scope"]
_QUICK_QUEUE_LOCK = threading.Lock()


class PoolRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    variants: list[Variant] = Field(default_factory=lambda: ["bm25", "dense_small", "hybrid_small"])
    depth: int = Field(default=10, ge=1, le=50)

    @model_validator(mode="after")
    def distinct_variants(self) -> "PoolRequest":
        if not self.variants or len(self.variants) != len(set(self.variants)):
            raise ValueError("Select at least one distinct variant")
        return self


class Rank(BaseModel):
    rank: int
    score: float


class PoolCandidate(BaseModel):
    content_hash: str
    chunk_id: str
    chunk_ids: list[str]
    aliases: list[Alias]
    ranks: dict[str, Rank] = Field(default_factory=dict)
    legacy_gold: bool = False
    proposal: bool = False
    manual: bool = False


class Coverage(BaseModel):
    depth: int
    filtered_chunks: int
    vectorized_chunks: int | None
    available: bool
    warnings: list[str]


class Pool(BaseModel):
    pool_id: str
    question_id: str
    created_at: datetime
    variants: dict[str, Coverage]
    candidates: list[PoolCandidate]
    warnings: list[str] = Field(default_factory=list)


class JudgmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question_id: str = Field(min_length=1)
    content_hash: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    label: Label | None
    notes: str = Field(default="", max_length=10000)
    source: Literal["pool", "manual"]
    reviewer: str = Field(min_length=1, max_length=200)


class Judgment(JudgmentInput):
    timestamp: datetime


class ManualInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    chunk_id: str = Field(min_length=1)


class Progress(BaseModel):
    question: QuestionSummary
    pool_id: str | None
    judged: int
    total: int


class NextPassage(BaseModel):
    pool_id: str
    judged: int
    total: int
    content_hash: str | None
    passage: ChunkDetail | None
    source: Literal["pool", "manual"] | None


class QuickReviewItem(BaseModel):
    question_id: str
    content_hash: str
    pool_id: str


class QuickReviewQueue(BaseModel):
    created_at: datetime
    selection: Literal["round-robin-type-question-sha256-v1"]
    target: int
    seconds_per_passage: int
    items: list[QuickReviewItem]


class QuickReviewNext(BaseModel):
    total: int
    judged: int
    seconds_per_passage: int
    question: QuestionSummary | None
    content_hash: str | None
    skip_token: str | None
    passage: ChunkDetail | None
    source: Literal["pool", "manual"] | None


class RevealItem(BaseModel):
    content_hash: str
    chunk_id: str
    label: Label
    ranks: dict[str, Rank]


class ScoreValues(BaseModel):
    n: int
    n5: int
    n10: int
    relevant_n5: int
    relevant_n10: int
    hit1: float | None
    precision5: float | None
    precision10: float | None
    recall5: float | None
    recall10: float | None
    mrr: float | None
    ndcg10: float | None
    unjudged5: float | None
    unjudged10: float | None


class ScoreGroup(BaseModel):
    overall: ScoreValues
    by_type: dict[str, ScoreValues]
    by_language: dict[str, ScoreValues]


class PooledVariantMetrics(BaseModel):
    variant: Variant
    strict: ScoreGroup
    lenient: ScoreGroup
    coverage: dict[str, Coverage]
    pool_ids: dict[str, str]
    abstention: dict[str, list[dict[str, object]]]
    missing_question_ids: list[str]


class PooledMetrics(BaseModel):
    notice: str = (
        "Provisional, small sample. Scores treat unjudged as nonrelevant for the numerator; "
        "unjudged counts are reported separately. Recall is relative to judged pool relevance, "
        "not a bound on true corpus recall."
    )
    variants: list[PooledVariantMetrics]


class PoolService:
    def __init__(self, evaluation: EvaluationService) -> None:
        self.evaluation = evaluation
        self.retrieval = evaluation.retrieval
        self.directory = evaluation.directory

    def pools(self) -> dict[str, Pool]:
        return {
            pool.question_id: pool
            for record in _read_jsonl(self.directory / "pools.jsonl")
            for pool in [Pool.model_validate(record)]
        }

    def judgments(self) -> dict[tuple[str, str], Judgment]:
        return {
            (judgment.question_id, judgment.content_hash): judgment
            for record in _read_jsonl(self.directory / "relevance_judgments.jsonl")
            for judgment in [Judgment.model_validate(record)]
        }

    def _question(self, question_id: str) -> QuestionSummary:
        question = self.evaluation.get_question(question_id)
        if question is None:
            raise KeyError(question_id)
        return question

    def _rows(self, chunk_id: str):
        chunks = self.retrieval.chunks
        if chunks.empty:
            return chunks
        return chunks.loc[chunks["chunk_id"].astype(str).eq(chunk_id)]

    def _add(self, candidates: dict[str, PoolCandidate], chunk_id: str) -> PoolCandidate:
        rows = self._rows(chunk_id)
        if rows.empty:
            raise ValueError(f"Passage not found: {chunk_id}")
        content_hash = str(rows.iloc[0]["chunk_content_hash"])
        if not content_hash or content_hash in ("nan", "None"):
            raise ValueError(f"Passage has no content hash: {chunk_id}")
        passage = self.retrieval.chunk_detail(chunk_id)
        if passage is None:
            raise ValueError(f"Passage not found: {chunk_id}")
        candidate = candidates.get(content_hash)
        if candidate is None:
            candidate = PoolCandidate(
                content_hash=content_hash, chunk_id=chunk_id, chunk_ids=[], aliases=[]
            )
            candidates[content_hash] = candidate
        if chunk_id not in candidate.chunk_ids:
            candidate.chunk_ids.append(chunk_id)
        self.retrieval._ensure_row_indexes()
        assert self.retrieval._hash_rows is not None
        matching = self.retrieval.chunks.loc[self.retrieval._hash_rows.get(content_hash, [])]
        for alias_id in matching["chunk_id"].astype(str):
            if alias_id not in candidate.chunk_ids:
                candidate.chunk_ids.append(alias_id)
        for alias in passage.also_in:
            if alias not in candidate.aliases:
                candidate.aliases.append(alias)
        return candidate

    def _add_ids(
        self, candidates: dict[str, PoolCandidate], ids: list[str], *, proposal: bool
    ) -> list[str]:
        missing = []
        for source_id in dict.fromkeys(ids):
            rows = self.retrieval._rows_for_doc_id(source_id)
            if rows.empty:
                rows = self._rows(source_id)
            if rows.empty:
                missing.append(source_id)
                continue
            for chunk_id in rows["chunk_id"].astype(str).unique():
                candidate = self._add(candidates, chunk_id)
                if proposal:
                    candidate.proposal = True
                else:
                    candidate.legacy_gold = True
        return missing

    def _save_pool(self, pool: Pool) -> Pool:
        _append_jsonl(self.directory / "pools.jsonl", pool.model_dump(mode="json"))
        return pool

    def build(self, question_id: str, request: PoolRequest) -> Pool:
        question = self._question(question_id)
        previous = self.pools().get(question_id)
        candidates = {
            candidate.content_hash: candidate.model_copy(deep=True)
            for candidate in (previous.candidates if previous else [])
        }
        coverage = dict(previous.variants) if previous else {}
        warnings = []
        variants = self.evaluation.run_variants(
            question, request.variants, allow_paid=False, depth=request.depth
        )
        for result in variants:
            if result.available:
                for candidate in candidates.values():
                    candidate.ranks.pop(result.variant, None)
                for rank, item in enumerate(result.results, 1):
                    candidate = self._add(candidates, item.chunk_id)
                    candidate.ranks.setdefault(result.variant, Rank(rank=rank, score=item.score))
                coverage[result.variant] = Coverage(
                    depth=request.depth,
                    filtered_chunks=result.filtered_chunks,
                    vectorized_chunks=result.vectorized_chunks,
                    available=True,
                    warnings=result.warnings,
                )
            elif result.variant not in coverage:
                coverage[result.variant] = Coverage(
                    depth=request.depth,
                    filtered_chunks=result.filtered_chunks,
                    vectorized_chunks=result.vectorized_chunks,
                    available=False,
                    warnings=result.warnings,
                )
            else:
                warnings.append(f"{result.variant} was unavailable; previous ranking retained.")
        proposals = [
            str(item)
            for record in _read_jsonl(self.directory / "gold_proposals.jsonl")
            if record.get("question_id") == question_id
            for item in record.get("proposed_gold_chunk_ids", [])
        ]
        missing = self._add_ids(candidates, question.original_gold_ids, proposal=False)
        missing += self._add_ids(candidates, proposals, proposal=True)
        if missing:
            warnings.append("Legacy candidates not found: " + ", ".join(sorted(set(missing))))
        return self._save_pool(
            Pool(
                pool_id=uuid4().hex,
                question_id=question_id,
                created_at=datetime.now(UTC),
                variants=coverage,
                candidates=list(candidates.values()),
                warnings=warnings,
            )
        )

    def manual(self, question_id: str, chunk_id: str) -> Pool:
        self._question(question_id)
        previous = self.pools().get(question_id)
        if previous is None:
            raise ValueError("Build a pool before adding a manual passage")
        candidates = {c.content_hash: c.model_copy(deep=True) for c in previous.candidates}
        candidate = self._add(candidates, chunk_id)
        candidate.manual = True
        return self._save_pool(
            Pool(
                pool_id=uuid4().hex,
                question_id=question_id,
                created_at=datetime.now(UTC),
                variants=previous.variants,
                candidates=list(candidates.values()),
                warnings=previous.warnings,
            )
        )

    def progress(self) -> list[Progress]:
        pools = self.pools()
        judgments = self.judgments()
        result = []
        for question in self.evaluation.questions():
            pool = pools.get(question.id)
            result.append(
                Progress(
                    question=question,
                    pool_id=pool.pool_id if pool else None,
                    total=len(pool.candidates) if pool else 0,
                    judged=sum(
                        (judgment := judgments.get((question.id, c.content_hash))) is not None
                        and judgment.label is not None
                        for c in (pool.candidates if pool else [])
                    ),
                )
            )
        return result

    def quick_queue(self) -> QuickReviewQueue | None:
        records = _read_jsonl(self.directory / "quick_review.jsonl")
        return QuickReviewQueue.model_validate(records[-1]) if records else None

    def create_quick_queue(self) -> QuickReviewQueue:
        """Freeze up to 60 unjudged candidates, balanced across question types."""
        with _QUICK_QUEUE_LOCK:
            return self._create_quick_queue()

    def _create_quick_queue(self) -> QuickReviewQueue:
        existing = self.quick_queue()
        if existing is not None:
            return existing
        pools = self.pools()
        judgments = self.judgments()
        by_type: dict[str, dict[str, list[QuickReviewItem]]] = defaultdict(dict)
        for question in self.evaluation.questions():
            pool = pools.get(question.id)
            if pool is None:
                continue
            items = [
                QuickReviewItem(
                    question_id=question.id, content_hash=c.content_hash, pool_id=pool.pool_id
                )
                for c in pool.candidates
                if (judgment := judgments.get((question.id, c.content_hash))) is None
                or judgment.label is None
            ]
            items.sort(
                key=lambda item: hashlib.sha256(
                    f"quick-v1:{item.question_id}:{item.content_hash}".encode()
                ).hexdigest()
            )
            if items:
                by_type[question.type][question.id] = items
        selected: list[QuickReviewItem] = []
        positions: dict[str, int] = defaultdict(int)
        while by_type and len(selected) < 60:
            for kind in sorted(by_type):
                questions = by_type[kind]
                ids = sorted(questions)
                index = positions[kind] % len(ids)
                question_id = ids[index]
                selected.append(questions[question_id].pop(0))
                if not questions[question_id]:
                    del questions[question_id]
                    positions[kind] = index
                else:
                    positions[kind] = index + 1
                if not questions:
                    del by_type[kind]
                if len(selected) == 60:
                    break
        if not selected:
            raise ValueError("No unjudged passages are available for a short review")
        queue = QuickReviewQueue(
            created_at=datetime.now(UTC),
            selection="round-robin-type-question-sha256-v1",
            target=60,
            seconds_per_passage=15,
            items=selected,
        )
        _append_jsonl(self.directory / "quick_review.jsonl", queue.model_dump(mode="json"))
        return queue

    def quick_next(self, skipped: set[str]) -> QuickReviewNext | None:
        queue = self.quick_queue()
        if queue is None:
            return None
        judgments = self.judgments()
        judged = sum(
            (judgment := judgments.get((item.question_id, item.content_hash))) is not None
            and judgment.label is not None
            for item in queue.items
        )
        pools = self.pools()
        for item in queue.items:
            key = (item.question_id, item.content_hash)
            skip_token = hashlib.sha256(
                f"{item.question_id}\0{item.content_hash}".encode()
            ).hexdigest()
            judgment = judgments.get(key)
            if skip_token in skipped or (judgment is not None and judgment.label is not None):
                continue
            pool = pools.get(item.question_id)
            if pool is None or not any(
                c.content_hash == item.content_hash for c in pool.candidates
            ):
                raise ValueError(
                    f"Short-review passage is no longer in the pool: {item.question_id}"
                )
            exclude = {
                c.content_hash for c in pool.candidates if c.content_hash != item.content_hash
            }
            result = self.next(item.question_id, exclude)
            if result.passage is None:
                raise ValueError(f"Short-review passage is unavailable: {item.question_id}")
            return QuickReviewNext(
                total=len(queue.items),
                judged=judged,
                seconds_per_passage=queue.seconds_per_passage,
                question=self._question(item.question_id),
                content_hash=item.content_hash,
                skip_token=skip_token,
                passage=result.passage,
                source=result.source,
            )
        return QuickReviewNext(
            total=len(queue.items),
            judged=judged,
            seconds_per_passage=queue.seconds_per_passage,
            question=None,
            content_hash=None,
            skip_token=None,
            passage=None,
            source=None,
        )

    def next(self, question_id: str, skip: set[str]) -> NextPassage:
        self._question(question_id)
        pool = self.pools().get(question_id)
        if pool is None:
            raise ValueError("Build a pool first")
        judgments = self.judgments()
        judged = sum(
            (j := judgments.get((question_id, c.content_hash))) is not None and j.label is not None
            for c in pool.candidates
        )
        ordered = sorted(
            pool.candidates,
            key=lambda c: hashlib.sha256(
                f"{question_id}:{pool.pool_id}:{c.content_hash}".encode()
            ).hexdigest(),
        )
        for candidate in ordered:
            judgment = judgments.get((question_id, candidate.content_hash))
            if candidate.content_hash in skip or (judgment and judgment.label is not None):
                continue
            self.retrieval._ensure_row_indexes()
            assert self.retrieval._hash_rows is not None
            matching = self.retrieval.chunks.loc[
                self.retrieval._hash_rows.get(candidate.content_hash, [])
            ]
            ids = candidate.chunk_ids + matching["chunk_id"].astype(str).tolist()
            passage = next(
                (
                    detail
                    for chunk_id in ids
                    if (detail := self.retrieval.chunk_detail(chunk_id)) is not None
                ),
                None,
            )
            if passage is None:
                raise ValueError(f"Pooled passage is missing: {candidate.content_hash}")
            passage.also_in = list(
                {
                    (a.filing_id, a.source_url): a for a in (passage.also_in + candidate.aliases)
                }.values()
            )
            return NextPassage(
                pool_id=pool.pool_id,
                judged=judged,
                total=len(pool.candidates),
                content_hash=candidate.content_hash,
                passage=passage,
                source="manual" if candidate.manual and not candidate.ranks else "pool",
            )
        return NextPassage(
            pool_id=pool.pool_id,
            judged=judged,
            total=len(pool.candidates),
            content_hash=None,
            passage=None,
            source=None,
        )

    def judge(self, data: JudgmentInput) -> Judgment:
        self._question(data.question_id)
        pool = self.pools().get(data.question_id)
        if pool is None:
            raise ValueError("Build a pool first")
        candidate = next((c for c in pool.candidates if c.content_hash == data.content_hash), None)
        rows = self._rows(data.chunk_id)
        if (
            candidate is None
            or rows.empty
            or str(rows.iloc[0]["chunk_content_hash"]) != data.content_hash
        ):
            raise ValueError("Passage does not belong to this pool")
        if data.label is None:
            previous = self.judgments().get((data.question_id, data.content_hash))
            if previous is None or previous.label is None:
                raise ValueError("There is no judgment to undo")
        judgment = Judgment(**data.model_dump(), timestamp=datetime.now(UTC))
        _append_jsonl(
            self.directory / "relevance_judgments.jsonl", judgment.model_dump(mode="json")
        )
        return judgment

    def reveal(self, question_id: str) -> list[RevealItem]:
        self._question(question_id)
        pool = self.pools().get(question_id)
        if pool is None:
            raise ValueError("Build a pool first")
        judgments = self.judgments()
        return [
            RevealItem(
                content_hash=c.content_hash, chunk_id=c.chunk_id, label=j.label, ranks=c.ranks
            )
            for c in pool.candidates
            if (j := judgments.get((question_id, c.content_hash))) is not None
            and j.label is not None
        ]


def _values(items: list[dict[str, float | None]]) -> ScoreValues:
    def average(name: str) -> float | None:
        values = [value for item in items if (value := item[name]) is not None]
        return sum(values) / len(values) if values else None

    return ScoreValues(
        n=len(items),
        n5=sum(item["precision5"] is not None for item in items),
        n10=sum(item["precision10"] is not None for item in items),
        relevant_n5=sum(item["recall5"] is not None for item in items),
        relevant_n10=sum(item["recall10"] is not None for item in items),
        **{
            key: average(key)
            for key in (
                "hit1",
                "precision5",
                "precision10",
                "recall5",
                "recall10",
                "mrr",
                "ndcg10",
                "unjudged5",
                "unjudged10",
            )
        },
    )


def _score(
    pool: Pool, variant: str, judgments: dict[tuple[str, str], Judgment], *, lenient: bool
) -> dict[str, float | None]:
    relevant = {"yes", "partial"} if lenient else {"yes"}
    labels = {
        c.content_hash: j.label
        if (j := judgments.get((pool.question_id, c.content_hash)))
        else None
        for c in pool.candidates
    }
    relevant_total = sum(label in relevant for label in labels.values())
    ranked = sorted(
        (c for c in pool.candidates if variant in c.ranks),
        key=lambda c: c.ranks[variant].rank,
    )
    # Preserve the variant's original ranks even if duplicate content occupied a rank.
    hit_ranks = [c.ranks[variant].rank for c in ranked if labels[c.content_hash] in relevant]
    first = min(hit_ranks, default=None)
    depth = pool.variants[variant].depth
    dcg = sum(1 / math.log2(rank + 1) for rank in hit_ranks if rank <= 10)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(10, relevant_total) + 1))
    result: dict[str, float | None] = {
        "hit1": float(1 in hit_ranks),
        "mrr": 1 / first if first is not None else 0.0,
        "ndcg10": dcg / ideal if ideal and depth >= 10 else None,
    }
    for k in (5, 10):
        if depth < k:
            result[f"precision{k}"] = None
            result[f"recall{k}"] = None
            result[f"unjudged{k}"] = None
            continue
        hits = sum(rank <= k for rank in hit_ranks)
        result[f"precision{k}"] = hits / k
        result[f"recall{k}"] = hits / relevant_total if relevant_total else None
        result[f"unjudged{k}"] = float(
            sum(c.ranks[variant].rank <= k and labels[c.content_hash] is None for c in ranked)
        )
    return result


def pooled_metrics(service: PoolService, variants: list[Variant]) -> PooledMetrics:
    pools = service.pools()
    judgments = service.judgments()
    questions = service.evaluation.questions()
    output = []
    for variant in variants:
        modes: dict[bool, list[tuple[QuestionSummary, dict[str, float | None]]]] = {
            False: [],
            True: [],
        }
        coverage = {}
        pool_ids = {}
        missing = []
        abstention: dict[str, list[dict[str, object]]] = {"no_yes": [], "has_yes": []}
        for question in questions:
            pool = pools.get(question.id)
            info = pool.variants.get(variant) if pool else None
            if pool is not None and info is not None:
                coverage[question.id] = info
                pool_ids[question.id] = pool.pool_id
            if pool is None or info is None or not info.available:
                missing.append(question.id)
                continue
            for lenient, items in modes.items():
                items.append((question, _score(pool, variant, judgments, lenient=lenient)))
            has_yes = any(
                (j := judgments.get((question.id, c.content_hash))) is not None and j.label == "yes"
                for c in pool.candidates
            )
            ranked = sorted(
                (c for c in pool.candidates if variant in c.ranks),
                key=lambda c: c.ranks[variant].rank,
            )
            unjudged = sum(
                (j := judgments.get((question.id, c.content_hash))) is None or j.label is None
                for c in pool.candidates
            )
            abstention["has_yes" if has_yes else "no_yes"].append(
                {
                    "question_id": question.id,
                    "top_score": ranked[0].ranks[variant].score if ranked else None,
                    "unjudged": unjudged,
                }
            )
        groups = {}
        for lenient, items in modes.items():
            types: dict[str, list[dict[str, float | None]]] = defaultdict(list)
            languages: dict[str, list[dict[str, float | None]]] = defaultdict(list)
            for question, score in items:
                types[question.type].append(score)
                languages[question.language].append(score)
            groups[lenient] = ScoreGroup(
                overall=_values([score for _, score in items]),
                by_type={key: _values(value) for key, value in types.items()},
                by_language={key: _values(value) for key, value in languages.items()},
            )
        output.append(
            PooledVariantMetrics(
                variant=variant,
                strict=groups[False],
                lenient=groups[True],
                coverage=coverage,
                pool_ids=pool_ids,
                abstention=abstention,
                missing_question_ids=missing,
            )
        )
    return PooledMetrics(variants=output)
