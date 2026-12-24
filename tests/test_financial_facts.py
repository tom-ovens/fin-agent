import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

import duckdb
import pandas as pd
import pytest
from typer.testing import CliRunner

from finagent import cli
from finagent.facts.extractor import (
    ArelleFactExtractor,
    discover_xbrl_packages,
)
from finagent.facts.models import MetricRegistry, XbrlPackage
from finagent.facts.registry import load_metric_registry, map_financial_facts
from finagent.facts.storage import read_xbrl_facts, upsert_xbrl_facts
from finagent.universe import Stock, load_universe
from finagent.validation import validate_financial_facts

FIXTURE_DIRECTORY = Path(__file__).parent / "fixtures" / "financial_facts"
SAMPLE_PACKAGES = {
    "AI.PA": ("air_liquide_urd_2025.xbri", "FR0000120073"),
    "BNP.PA": ("bnp_paribas_urd_2025.zip", "FR0000131104"),
    "MC.PA": ("lvmh_urd_2025.xbri", "FR0000121014"),
    "SAN.PA": ("sanofi_urd_2025.zip", "FR0000120578"),
    "TTE.PA": ("totalenergies_urd_2025.zip", "FR0000120271"),
}


def _synthetic_package(tmp_path: Path) -> XbrlPackage:
    package_path = tmp_path / "synthetic.xbri"
    with zipfile.ZipFile(package_path, "w") as archive:
        archive.write(FIXTURE_DIRECTORY / "tiny.xhtml", "TinyPackage/reports/tiny.xhtml")
        archive.write(FIXTURE_DIRECTORY / "tiny.xsd", "TinyPackage/tiny.xsd")
    return XbrlPackage(
        path=package_path,
        filing_id="LOCAL:synthetic.xbri",
        ticker="AI.PA",
        isin="FR0000120073",
    )


def _synthetic_facts(tmp_path: Path):
    return ArelleFactExtractor(tmp_path / "taxonomy-cache").extract(_synthetic_package(tmp_path))


def test_arelle_extractor_preserves_transforms_periods_units_and_dimensions(tmp_path):
    facts = _synthetic_facts(tmp_path)
    by_id = {fact.source_fact_id: fact for fact in facts}

    assert by_id["rev-a"].value == Decimal("1234.56")
    assert by_id["rev-a"].raw_value == "1.234,56"
    assert by_id["rev-a"].scale == 0
    assert by_id["rev-a"].decimals == "-2"
    assert by_id["profit-scaled"].value == Decimal(1250000)
    assert by_id["profit-scaled"].scale == 6
    assert by_id["profit-scaled"].decimals == "INF"
    assert by_id["profit-negative"].value == Decimal("-12.5")
    assert by_id["profit-negative"].source_sign == "-"
    assert by_id["profit-zero"].value == Decimal(0)
    assert by_id["profit-nil"].is_nil
    assert by_id["profit-nil"].value is None

    eps = by_id["eps"]
    assert eps.value == Decimal("2.75")
    assert eps.unit == "iso4217:EUR/xbrli:shares"
    assert eps.currency == "EUR"
    assert eps.period_type == "duration"
    assert eps.period_start.isoformat() == "2025-01-01"
    assert eps.period_end.isoformat() == "2025-12-31"

    instant = by_id["assets"]
    assert instant.period_type == "instant"
    assert instant.period_start is None
    assert instant.period_end.isoformat() == "2025-12-31"
    segment = by_id["segment-revenue"]
    assert segment.dimensions == {
        "{https://example.test/taxonomy}BusinessAxis": "{https://example.test/taxonomy}RetailMember"
    }
    assert by_id["extension"].concept_qname == "ex:CustomMetric"
    assert by_id["rev-a"].duplicate_status == "conflicting"
    assert by_id["rev-b"].duplicate_status == "conflicting"
    assert by_id["rev-c"].duplicate_status == "conflicting"
    assert by_id["assets"].duplicate_status == "identical"
    assert by_id["assets-duplicate"].duplicate_status == "identical"
    assert all(fact.source_locator for fact in facts)


def test_registry_maps_exact_concepts_and_deduplicates_but_retains_conflicts(tmp_path):
    registry = MetricRegistry(
        metrics={
            "revenue": [
                {
                    "concept_qname": "ex:Revenue",
                    "basis": "ifrs",
                    "applies_to": ["AI.PA"],
                    "notes": "Synthetic test mapping.",
                    "reviewed": True,
                }
            ],
            "extension_metric": [
                {
                    "concept_qname": "ex:CustomMetric",
                    "basis": "adjusted",
                    "applies_to": ["AI.PA"],
                    "notes": "Synthetic extension mapping.",
                    "reviewed": False,
                }
            ],
        }
    )
    mapped = map_financial_facts(_synthetic_facts(tmp_path), registry)
    revenue = [fact for fact in mapped if fact.metric == "revenue"]

    assert len(revenue) == 3
    identical = next(fact for fact in revenue if fact.value == Decimal("1234.56"))
    assert identical.duplicate_status == "conflicting"
    assert len(identical.source_locators) == 2
    assert len(identical.source_details) == 2
    extension = next(fact for fact in mapped if fact.concept_qname == "ex:CustomMetric")
    assert extension.mapping_reviewed is False


def test_metric_registry_contains_only_sample_package_mappings():
    registry = load_metric_registry()

    assert registry.mappings_for("TTE.PA", "ifrs-full:ProfitLossFromOperatingActivities") == []
    sanofi_net_sales = registry.mappings_for("SAN.PA", "ifrs-full:RevenueFromSaleOfGoods")
    sanofi_other_revenue = registry.mappings_for("SAN.PA", "ifrs-full:OtherRevenue")
    assert sanofi_net_sales[0][0] == "net_sales"
    assert sanofi_other_revenue[0][0] == "other_revenue"
    assert registry.mappings_for("SAN.PA", "ifrs-full:Revenue") == []
    totalenergies_revenue = registry.mappings_for(
        "TTE.PA", "ifrs-full:RevenueFromContractsWithCustomers"
    )
    assert totalenergies_revenue[0][0] == "revenue"
    assert "excise taxes" in totalenergies_revenue[0][1].notes
    excluding_excise = registry.mappings_for(
        "TTE.PA", "tot:RevenueFromContractsWithCustomersExcludingExciseTax"
    )
    assert excluding_excise[0][0] == "revenue_excluding_excise_tax"
    assert "Excludes excise taxes" in excluding_excise[0][1].notes
    assert (
        registry.mappings_for(
            "MC.PA",
            "LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVentures",
        )[0][1].basis
        == "ifrs_extension"
    )
    operating_result = "lvmh_operating_result"
    first_associates_concept = registry.mappings_for(
        "MC.PA",
        "LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVentures",
    )[0]
    second_associates_concept = registry.mappings_for(
        "MC.PA",
        "LVM:ProfitLossFromOperatingActivitiesAfterShareOfProfitLossOfAssociatesAndJointVenturesInOperatingActivity",
    )[0]
    assert first_associates_concept[0] == operating_result
    assert second_associates_concept[0] == operating_result
    assert first_associates_concept[1].basis == "ifrs_extension"
    assert second_associates_concept[1].basis == "ifrs_extension"
    assert first_associates_concept[1].reviewed is True
    assert second_associates_concept[1].reviewed is True
    assert "identical FY2025 sample values" in first_associates_concept[1].notes
    assert any(
        allowance.ticker == "MC.PA" and allowance.metric == operating_result
        for allowance in registry.allow_multiple_concepts
    )
    assert (
        registry.mappings_for(
            "BNP.PA",
            "bnpp:GrossOperatingIncomeFromContinuingActivities",
        )[0][1].reviewed
        is False
    )
    assert (
        registry.mappings_for(
            "MC.PA",
            "LVM:ProfitLossFromOperatingActivitiesRecurringIncludingShareOfProfitOfEquityAccountedInvestees",
        )[0][1].reviewed
        is True
    )


def test_metric_registry_rejects_concept_collisions_unless_allowed():
    mappings = {
        "same_metric": [
            {
                "concept_qname": "ex:FirstMeasure",
                "basis": "ifrs",
                "applies_to": ["AI.PA"],
                "notes": "First synthetic measure.",
                "reviewed": True,
            },
            {
                "concept_qname": "ex:SecondMeasure",
                "basis": "ifrs",
                "applies_to": ["AI.PA"],
                "notes": "Second synthetic measure.",
                "reviewed": True,
            },
        ]
    }

    with pytest.raises(ValueError, match="Multiple concepts map to AI.PA same_metric"):
        MetricRegistry(metrics=mappings)

    allowed = MetricRegistry(
        metrics=mappings,
        allow_multiple_concepts=[{"ticker": "AI.PA", "metric": "same_metric"}],
    )
    assert len(allowed.metrics["same_metric"]) == 2


def test_xbrl_fact_upsert_is_idempotent_and_duckdb_reads_decimal(tmp_path):
    facts = map_financial_facts(
        _synthetic_facts(tmp_path),
        MetricRegistry(
            metrics={
                "revenue": [
                    {
                        "concept_qname": "ex:Revenue",
                        "basis": "ifrs",
                        "applies_to": ["AI.PA"],
                        "notes": "Synthetic test mapping.",
                        "reviewed": True,
                    }
                ]
            }
        ),
    )
    path = tmp_path / "financial_facts.parquet"

    assert upsert_xbrl_facts(facts, path) == 3
    assert upsert_xbrl_facts(facts, path) == 3
    stored = read_xbrl_facts(path)
    assert len(stored) == 3
    assert stored["value"].map(lambda value: isinstance(value, Decimal)).all()
    result = (
        duckdb.connect()
        .execute(
            "SELECT CAST(value AS VARCHAR) FROM read_parquet(?) "
            "WHERE metric = 'revenue' ORDER BY value",
            [str(path)],
        )
        .fetchall()
    )
    assert result == [("25.00",), ("1234.56",), ("1234.57",)]
    assert (
        upsert_xbrl_facts(
            [facts[0]],
            path,
            replace_source_filing_ids={"LOCAL:synthetic.xbri"},
        )
        == 1
    )
    assert len(read_xbrl_facts(path)) == 1


def test_package_discovery_uses_zip_signature_and_universe_mapping(tmp_path):
    root = tmp_path / "filings"
    root.mkdir()
    package_path = root / "air_liquide.custom"
    with zipfile.ZipFile(package_path, "w") as archive:
        archive.write(FIXTURE_DIRECTORY / "tiny.xhtml", "TinyPackage/reports/tiny.xhtml")
        archive.write(FIXTURE_DIRECTORY / "tiny.xsd", "TinyPackage/tiny.xsd")

    packages = discover_xbrl_packages(root, load_universe())

    assert len(packages) == 1
    assert packages[0].ticker == "AI.PA"
    assert packages[0].isin == "FR0000120073"
    assert packages[0].filing_id == "LOCAL:air_liquide.custom"


def test_package_discovery_uses_existing_filing_metadata_id(tmp_path):
    root = tmp_path / "filings"
    root.mkdir()
    package_path = root / "air_liquide.custom"
    with zipfile.ZipFile(package_path, "w") as archive:
        archive.write(FIXTURE_DIRECTORY / "tiny.xhtml", "TinyPackage/reports/tiny.xhtml")
        archive.write(FIXTURE_DIRECTORY / "tiny.xsd", "TinyPackage/tiny.xsd")
    metadata = pd.DataFrame(
        [
            {
                "filing_id": "AMF:12345_20250101",
                "ticker": "AI.PA",
                "isin": "FR0000120073",
                "raw_path": str(package_path),
            }
        ]
    )

    packages = discover_xbrl_packages(root, load_universe(), metadata)

    assert packages[0].filing_id == "AMF:12345_20250101"


def test_extract_facts_command_selects_ticker_and_stores_both_tables(monkeypatch, tmp_path):
    package = _synthetic_package(tmp_path)
    raw_fact = _synthetic_facts(tmp_path)[0]
    mapped_fact = raw_fact.model_copy(update={"metric": "revenue", "basis": "ifrs"})
    stored = []

    class FakeExtractor:
        def extract(self, selected_package):
            assert selected_package == package
            return [raw_fact]

    monkeypatch.setattr(
        cli,
        "_load_universe",
        lambda: [
            Stock(
                ticker="AI.PA",
                name="Air Liquide",
                isin="FR0000120073",
                sector="Industrials",
            )
        ],
    )
    monkeypatch.setattr(cli, "FILINGS_PATH", tmp_path / "missing-filings.parquet")
    monkeypatch.setattr(cli, "XBRL_FILINGS_DIR", tmp_path / "raw")
    monkeypatch.setattr(
        cli,
        "discover_xbrl_packages",
        lambda *_: [package],
    )
    monkeypatch.setattr(cli, "ArelleFactExtractor", FakeExtractor)
    monkeypatch.setattr(cli, "load_metric_registry", lambda: object())
    monkeypatch.setattr(
        cli,
        "map_financial_facts",
        lambda *_: [mapped_fact],
    )

    def fake_upsert(facts, path, *, replace_source_filing_ids):
        stored.append((facts, path, replace_source_filing_ids))
        return len(facts)

    monkeypatch.setattr(
        cli,
        "upsert_xbrl_facts",
        fake_upsert,
    )
    monkeypatch.setattr(cli, "RAW_XBRL_FACTS_PATH", tmp_path / "raw-facts.parquet")
    monkeypatch.setattr(cli, "FINANCIAL_FACTS_PATH", tmp_path / "mapped-facts.parquet")

    result = CliRunner().invoke(cli.app, ["extract-facts", "--ticker", "AI.PA"])

    assert result.exit_code == 0
    assert "Extracted 1 numeric source facts" in result.output
    assert stored == [
        ([raw_fact], tmp_path / "raw-facts.parquet", {"LOCAL:synthetic.xbri"}),
        ([mapped_fact], tmp_path / "mapped-facts.parquet", {"LOCAL:synthetic.xbri"}),
    ]


def test_facts_show_excludes_dimensions_unless_requested(monkeypatch, tmp_path):
    registry = MetricRegistry(
        metrics={
            "revenue": [
                {
                    "concept_qname": "ex:Revenue",
                    "basis": "ifrs",
                    "applies_to": ["AI.PA"],
                    "notes": "Synthetic test mapping.",
                    "reviewed": True,
                }
            ]
        }
    )
    facts = map_financial_facts(_synthetic_facts(tmp_path), registry)
    consolidated_fact = next(
        fact for fact in facts if fact.metric == "revenue" and not fact.dimensions
    )
    prior_year_fact = consolidated_fact.model_copy(
        update={
            "fact_id": "prior-year-revenue",
            "period_start": date(2024, 1, 1),
            "period_end": date(2024, 12, 31),
            "source_filing_id": "LOCAL:synthetic-2024",
            "source_locator": "LOCAL:synthetic-2024::tiny.xhtml#prior-year",
            "source_locators": ["LOCAL:synthetic-2024::tiny.xhtml#prior-year"],
        }
    )
    facts.append(prior_year_fact)
    path = tmp_path / "financial_facts.parquet"
    upsert_xbrl_facts(facts, path)
    monkeypatch.setattr(cli, "FINANCIAL_FACTS_PATH", path)
    runner = CliRunner()

    consolidated = runner.invoke(
        cli.app,
        ["facts-show", "--ticker", "AI.PA", "--metric", "revenue"],
    )
    prior_year = runner.invoke(
        cli.app,
        ["facts-show", "--ticker", "AI.PA", "--metric", "revenue", "--period", "2024"],
    )
    with_dimensions = runner.invoke(
        cli.app,
        [
            "facts-show",
            "--ticker",
            "AI.PA",
            "--metric",
            "revenue",
            "--period",
            "2025",
            "--include-dimensions",
        ],
    )

    assert consolidated.exit_code == 0
    assert "basis=ifrs" in consolidated.output
    assert "notes=Synthetic test mapping." in consolidated.output
    assert "period=2025" in consolidated.output
    assert "period=2024" not in consolidated.output
    assert "mapping_reviewed=true" in consolidated.output
    assert "segment-revenue" not in consolidated.output
    assert prior_year.exit_code == 0
    assert "period=2024-01-01..2024-12-31" in prior_year.output
    assert with_dimensions.exit_code == 0
    assert "segment-revenue" in with_dimensions.output


def test_validate_financial_facts_reports_bad_provenance_units_and_values(tmp_path):
    facts = map_financial_facts(
        _synthetic_facts(tmp_path),
        MetricRegistry(
            metrics={
                "revenue": [
                    {
                        "concept_qname": "ex:Revenue",
                        "basis": "ifrs",
                        "applies_to": ["AI.PA"],
                        "notes": "Synthetic test mapping.",
                        "reviewed": True,
                    }
                ]
            }
        ),
    )
    raw = pd.DataFrame([fact.model_dump(mode="python") for fact in _synthetic_facts(tmp_path)])
    mapped = pd.DataFrame([fact.model_dump(mode="python") for fact in facts])
    mapped.loc[mapped["metric"].eq("revenue"), "source_locator"] = ""
    mapped.loc[mapped["metric"].eq("revenue"), "unit"] = "USD"
    mapped.loc[mapped["metric"].eq("revenue"), "value"] = Decimal(0)

    report = validate_financial_facts(
        raw,
        mapped,
        [Stock(ticker="AI.PA", name="Air Liquide", isin="FR0000120073", sector="Industrials")],
    )

    assert {
        "conflicting_raw_duplicate_facts",
        "conflicting_mapped_duplicate_facts",
        "missing_mapped_fact_locator",
        "nonpositive_revenue_fact",
    } <= {issue.code for issue in report.issues}


def test_validate_financial_facts_flags_conflicting_mapped_concepts(tmp_path):
    facts = _synthetic_facts(tmp_path)
    first = next(fact for fact in facts if fact.source_fact_id == "rev-a")
    second_source = next(fact for fact in facts if fact.source_fact_id == "extension")
    second = second_source.model_copy(
        update={
            "ticker": first.ticker,
            "isin": first.isin,
            "period_start": first.period_start,
            "period_end": first.period_end,
            "period_type": first.period_type,
            "context_id": first.context_id,
            "dimensions": first.dimensions,
            "unit": first.unit,
            "currency": first.currency,
            "value": first.value,
            "duplicate_status": "single",
        }
    )
    first = first.model_copy(update={"duplicate_status": "single"})
    metric = "lvmh_operating_result"
    registry = MetricRegistry(
        metrics={
            metric: [
                {
                    "concept_qname": "ex:Revenue",
                    "basis": "ifrs_extension",
                    "applies_to": ["AI.PA"],
                    "notes": "Synthetic first concept.",
                    "reviewed": False,
                },
                {
                    "concept_qname": "ex:CustomMetric",
                    "basis": "ifrs_extension",
                    "applies_to": ["AI.PA"],
                    "notes": "Synthetic second concept.",
                    "reviewed": False,
                },
            ]
        },
        allow_multiple_concepts=[{"ticker": "AI.PA", "metric": metric}],
    )
    universe = [
        Stock(ticker="AI.PA", name="Air Liquide", isin="FR0000120073", sector="Industrials")
    ]

    identical_mapped = map_financial_facts([first, second], registry)
    assert len(identical_mapped) == 2
    identical_report = validate_financial_facts(
        pd.DataFrame([first.model_dump(mode="python"), second.model_dump(mode="python")]),
        pd.DataFrame([fact.model_dump(mode="python") for fact in identical_mapped]),
        universe,
    )
    assert "conflicting_metric_concept_values" not in {
        issue.code for issue in identical_report.issues
    }

    conflicting_second = second.model_copy(update={"value": first.value + Decimal(1)})
    conflicting_mapped = map_financial_facts([first, conflicting_second], registry)
    conflicting_report = validate_financial_facts(
        pd.DataFrame(
            [first.model_dump(mode="python"), conflicting_second.model_dump(mode="python")]
        ),
        pd.DataFrame([fact.model_dump(mode="python") for fact in conflicting_mapped]),
        universe,
    )
    assert "conflicting_metric_concept_values" in {
        issue.code for issue in conflicting_report.issues
    }


@pytest.mark.local_data
@pytest.mark.parametrize(
    ("ticker", "filename", "isin"),
    [(ticker, filename, isin) for ticker, (filename, isin) in SAMPLE_PACKAGES.items()],
)
def test_real_sample_packages_load_offline_when_present(ticker, filename, isin):
    package_path = Path("data/raw/filings") / filename
    if not package_path.is_file():
        pytest.skip(f"Optional local sample package is absent: {package_path}")
    package = XbrlPackage(
        path=package_path,
        filing_id=f"LOCAL:{filename}",
        ticker=ticker,
        isin=isin,
    )

    facts = ArelleFactExtractor().extract(package)

    assert facts
