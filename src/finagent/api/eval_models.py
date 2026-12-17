"""Models for the local evaluation review workflow."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from finagent.api.models import ChunkDetail, SearchResult

Variant = Literal["bm25", "dense_small", "hybrid_small", "dense_large", "hybrid_large"]
VerdictName = Literal[
    "gold OK", "gold wrong", "other passage also valid", "question unclear", "system failure"
]


class VerdictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question_id: str = Field(min_length=1)
    verdict: VerdictName
    notes: str = Field(default="", max_length=10000)
    accepted_extra_gold_ids: list[str] = Field(default_factory=list)
    rejected_gold_ids: list[str] = Field(default_factory=list)
    reviewer: str = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def validate_ids(self) -> "VerdictInput":
        if any(not item.strip() for item in self.accepted_extra_gold_ids + self.rejected_gold_ids):
            raise ValueError("Gold identifiers must not be empty")
        if set(self.accepted_extra_gold_ids) & set(self.rejected_gold_ids):
            raise ValueError("A gold identifier cannot be both accepted and rejected")
        return self


class Verdict(VerdictInput):
    timestamp: datetime


class NewQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question: str = Field(min_length=1, max_length=5000)
    ticker: str = Field(min_length=1, max_length=30)
    doc_type: str | None = None
    as_of_date: date | None = None
    language: str = Field(min_length=1, max_length=30)
    type: str = Field(min_length=1, max_length=100)
    answerable: bool
    gold_chunk_ids: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_gold(self) -> "NewQuestion":
        if any(not item.strip() for item in self.gold_chunk_ids):
            raise ValueError("Gold identifiers must not be empty")
        if self.answerable != bool(self.gold_chunk_ids):
            raise ValueError(
                "Answerable questions require gold passages; unanswerable ones cannot have gold"
            )
        return self


class QuestionSummary(BaseModel):
    id: str
    question: str
    type: str
    language: str
    ticker: str
    doc_type: str | None = None
    as_of_date: date | None = None
    answerable: bool
    original_gold_ids: list[str]
    gold_chunk_ids: list[str]
    reviewed: bool
    latest_verdict: Verdict | None = None


class QuestionsResponse(BaseModel):
    questions: list[QuestionSummary]
    total: int
    reviewed: int
    unavailable_for_filter: list[str] = Field(default_factory=list)


class EvaluationResult(SearchResult):
    gold_hit: bool
    equivalent_reason: str | None = None


class VariantResult(BaseModel):
    variant: Variant
    model_id: str | None = None
    filtered_chunks: int
    vectorized_chunks: int | None = None
    available: bool
    warnings: list[str] = Field(default_factory=list)
    results: list[EvaluationResult] = Field(default_factory=list)


class QuestionDetail(BaseModel):
    question: QuestionSummary
    gold: list[ChunkDetail]
    missing_gold_ids: list[str]
    variants: list[VariantResult]


GoldCandidateStatus = Literal["accepted", "rejected", "unclear"]


class GoldCandidate(BaseModel):
    chunk_id: str
    passage: ChunkDetail
    ranks: dict[Variant, int] = Field(default_factory=dict)
    scores: dict[Variant, float] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)
    status: GoldCandidateStatus | None = None


class GoldCandidates(BaseModel):
    candidates: list[GoldCandidate]
    warnings: list[str] = Field(default_factory=list)
    corpus_chunk_count: int = Field(default=0, ge=0)
    corpus_filing_count: int = Field(default=0, ge=0)
    corpus_news_count: int = Field(default=0, ge=0)
    start_year: int | None = None
    end_year: int | None = None
    expected_period: str | None = None


class GoldCandidateReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    question_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)
    status: GoldCandidateStatus
    notes: str = Field(default="", max_length=10000)
    reviewer: str = Field(min_length=1, max_length=200)


class GoldCandidateReview(GoldCandidateReviewInput):
    timestamp: datetime


class MetricValues(BaseModel):
    n: int
    hit1: float | None
    recall5: float | None
    recall10: float | None
    mrr: float | None


class VariantMetrics(BaseModel):
    variant: Variant
    overall: MetricValues
    by_type: dict[str, MetricValues]
    by_language: dict[str, MetricValues]
    unavailable_question_ids: list[str]
    missing_gold_question_ids: list[str]
    filtered_chunks: int
    vectorized_chunks: int | None


class MetricsResponse(BaseModel):
    notice: str = "Provisional, small sample, unreviewed labels; not a model comparison."
    variants: list[VariantMetrics]
