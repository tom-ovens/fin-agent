"""Load and apply the reviewed financial metric registry."""

import hashlib
import json
from pathlib import Path

import yaml

from finagent.facts.models import FinancialFact, MetricRegistry

METRICS_PATH = Path(__file__).resolve().parents[3] / "config" / "metrics.yaml"


def load_metric_registry(path: Path = METRICS_PATH) -> MetricRegistry:
    """Load exact XBRL concept mappings from YAML."""
    with path.open(encoding="utf-8") as metrics_file:
        contents = yaml.safe_load(metrics_file)
    if not isinstance(contents, dict) or not isinstance(contents.get("metrics"), dict):
        raise TypeError(f"Metric registry at {path} must contain a metrics mapping")
    return MetricRegistry.model_validate(contents)


def map_financial_facts(
    facts: list[FinancialFact],
    registry: MetricRegistry,
) -> list[FinancialFact]:
    """Map facts by exact QName, retaining all unmapped facts in the input."""
    mapped: list[FinancialFact] = []
    for fact in facts:
        for metric, mapping in registry.mappings_for(fact.ticker, fact.concept_qname):
            if fact.is_nil or fact.value is None:
                continue
            mapped.append(
                fact.model_copy(
                    update={
                        "metric": metric,
                        "basis": mapping.basis,
                        "mapping_reviewed": mapping.reviewed,
                        "mapping_notes": mapping.notes,
                    }
                )
            )
    return deduplicate_mapped_facts(mapped)


def deduplicate_mapped_facts(facts: list[FinancialFact]) -> list[FinancialFact]:
    """Collapse identical normalized facts while retaining every source locator."""
    groups: dict[str, list[FinancialFact]] = {}
    for fact in facts:
        identity = [
            fact.source_filing_id,
            fact.ticker,
            fact.isin,
            fact.metric,
            fact.basis,
            fact.concept_qname,
            fact.context_id,
            fact.dimensions,
            fact.unit,
            fact.value,
        ]
        identity_text = json.dumps(identity, sort_keys=True, default=str, separators=(",", ":"))
        identity_hash = hashlib.sha256(identity_text.encode("utf-8")).hexdigest()
        groups.setdefault(identity_hash, []).append(fact)

    deduplicated = []
    for identity_hash, group in groups.items():
        first = group[0]
        source_locators = list(
            dict.fromkeys(locator for item in group for locator in item.source_locators)
        )
        source_fact_ids = list(
            dict.fromkeys(source_id for item in group for source_id in item.source_fact_ids)
        )
        source_details = [detail for item in group for detail in item.source_details]
        duplicate_status = first.duplicate_status
        if duplicate_status != "conflicting" and len(group) > 1:
            duplicate_status = "identical"
        deduplicated.append(
            first.model_copy(
                update={
                    "fact_id": identity_hash,
                    "source_locator": source_locators[0]
                    if source_locators
                    else first.source_locator,
                    "source_locators": source_locators,
                    "source_fact_id": source_fact_ids[0] if source_fact_ids else None,
                    "source_fact_ids": source_fact_ids,
                    "source_details": source_details,
                    "duplicate_status": duplicate_status,
                }
            )
        )
    return deduplicated
