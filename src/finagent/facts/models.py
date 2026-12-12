"""Models for extracted XBRL facts and their reviewed metric mappings."""

import json
import math
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

FactBasis = Literal["ifrs", "ifrs_extension", "recurring", "adjusted", "bank_specific"]
FactPeriodType = Literal["instant", "duration", "unknown"]
DuplicateStatus = Literal["single", "identical", "conflicting"]


class FinancialFact(BaseModel):
    """One numeric XBRL fact with transformation and source provenance."""

    model_config = ConfigDict(frozen=True)

    fact_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    isin: str = Field(min_length=1)
    period_start: date | None
    period_end: date | None
    period_type: FactPeriodType
    metric: str | None
    value: Decimal | None
    currency: str | None
    unit: str | None
    scale: int | None
    decimals: str | None
    concept_qname: str = Field(min_length=1)
    taxonomy_namespace: str = Field(min_length=1)
    context_id: str | None
    dimensions: dict[str, str] = Field(default_factory=dict)
    raw_value: str | None
    source_sign: str | None
    unit_ref: str | None
    source_filing_id: str = Field(min_length=1)
    source_locator: str = Field(min_length=1)
    extraction_method: str = Field(min_length=1)
    confidence: Literal["high", "medium", "low", "unreviewed"] = "unreviewed"
    revision_status: str | None = None
    supersedes_fact_id: str | None = None
    basis: FactBasis | None = None
    mapping_reviewed: bool | None = None
    mapping_notes: str | None = None
    is_nil: bool = False
    source_fact_id: str | None = None
    source_fact_ids: list[str] = Field(default_factory=list)
    source_locators: list[str] = Field(default_factory=list)
    source_details: list[dict[str, str | int | None]] = Field(default_factory=list)
    duplicate_group_id: str | None = None
    duplicate_status: DuplicateStatus = "single"


class MetricMapping(BaseModel):
    """One exact taxonomy concept mapping to a queryable metric."""

    model_config = ConfigDict(frozen=True)

    concept_qname: str = Field(min_length=1)
    basis: FactBasis
    applies_to: list[str] | Literal["all"]
    notes: str
    reviewed: bool

    def applies_to_ticker(self, ticker: str) -> bool:
        """Return whether this mapping is enabled for the supplied ticker."""
        return self.applies_to == "all" or ticker in self.applies_to


class MetricCollisionAllowance(BaseModel):
    """Explicitly permit multiple concepts for one ticker/metric pair."""

    ticker: str = Field(min_length=1)
    metric: str = Field(min_length=1)


class MetricRegistry(BaseModel):
    """Metric mappings loaded from the project YAML registry."""

    model_config = ConfigDict(frozen=True)

    metrics: dict[str, list[MetricMapping]]
    allow_multiple_concepts: list[MetricCollisionAllowance] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_metric_concepts(self) -> "MetricRegistry":
        seen: set[tuple[str, str, str]] = set()
        global_concepts: dict[str, set[str]] = {}
        ticker_concepts: dict[tuple[str, str], set[str]] = {}
        for metric, mappings in self.metrics.items():
            for mapping in mappings:
                if mapping.applies_to == "all":
                    global_concepts.setdefault(metric, set()).add(mapping.concept_qname)
                    tickers = ["*"]
                else:
                    tickers = mapping.applies_to
                for ticker in tickers:
                    key = (ticker, metric, mapping.concept_qname)
                    if key in seen:
                        raise ValueError(
                            f"Duplicate mapping for {ticker} {metric} {mapping.concept_qname}"
                        )
                    seen.add(key)

                    if ticker != "*":
                        ticker_concepts.setdefault((ticker, metric), set()).add(
                            mapping.concept_qname
                        )

        allowed = {
            (allowance.ticker, allowance.metric) for allowance in self.allow_multiple_concepts
        }
        collisions = {
            key
            for key, concepts in ticker_concepts.items()
            if len(concepts | global_concepts.get(key[1], set())) > 1 and key not in allowed
        }
        collisions.update(
            ("*", metric)
            for metric, concepts in global_concepts.items()
            if len(concepts) > 1 and ("*", metric) not in allowed
        )
        if collisions:
            ticker, metric = min(collisions)
            raise ValueError(
                f"Multiple concepts map to {ticker} {metric}; add an explicit "
                "allow_multiple_concepts entry if this is intentional"
            )
        return self

    def mappings_for(self, ticker: str, concept_qname: str) -> list[tuple[str, MetricMapping]]:
        """Return exact concept mappings applicable to a ticker."""
        return [
            (metric, mapping)
            for metric, mappings in self.metrics.items()
            for mapping in mappings
            if mapping.concept_qname == concept_qname and mapping.applies_to_ticker(ticker)
        ]


class XbrlPackage(BaseModel):
    """A local XBRL package associated with the project's issuer universe."""

    model_config = ConfigDict(frozen=True)

    path: Path
    filing_id: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    isin: str = Field(min_length=1)


def has_dimensions(value: object) -> bool:
    """Return whether a model or serialized fact contains XBRL dimensions."""
    if value is None:
        return False
    if isinstance(value, dict):
        return bool(value)
    if isinstance(value, str):
        dimensions = json.loads(value)
        if not isinstance(dimensions, dict):
            raise TypeError("Stored fact dimensions must be a JSON object")
        return bool(dimensions)
    if isinstance(value, float) and math.isnan(value):
        return False
    raise TypeError("Stored fact dimensions must be a JSON object")
