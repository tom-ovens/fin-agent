"""Offline Arelle extraction and local XBRL-package discovery."""

import hashlib
import json
import re
import unicodedata
import zipfile
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol

import pandas as pd
from arelle import Cntlr, XmlUtil
from arelle.FileSource import openFileSource
from arelle.utils.EntryPointDetection import filesourceEntrypointFiles

from finagent.facts.models import FinancialFact, XbrlPackage
from finagent.universe import Stock

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_TAXONOMY_CACHE = PROJECT_ROOT / "data" / "raw" / "taxonomies" / "arelle"
ISO4217_NAMESPACE = "http://www.xbrl.org/2003/iso4217"


class XbrlExtractionError(ValueError):
    """Raised when an XBRL package cannot be interpreted safely."""


class XbrlFactExtractor(Protocol):
    """Interface for deterministic extraction of numeric XBRL facts."""

    def extract(self, package: XbrlPackage) -> list[FinancialFact]:
        """Return every numeric source fact from a local XBRL package."""
        ...


def discover_xbrl_packages(
    filings_directory: Path,
    universe: list[Stock],
    filing_metadata: pd.DataFrame | None = None,
) -> list[XbrlPackage]:
    """Find ZIP-signature packages and associate them with known issuer metadata."""
    root = filings_directory.resolve()
    metadata_by_path: dict[Path, dict[str, str]] = {}
    if filing_metadata is not None and not filing_metadata.empty:
        for row in filing_metadata.to_dict(orient="records"):
            raw_path = row.get("raw_path")
            if not raw_path:
                continue
            package_path = Path(str(raw_path))
            if not package_path.is_absolute():
                package_path = (Path.cwd() / package_path).resolve()
            metadata_by_path[package_path] = {
                "filing_id": str(row.get("filing_id") or ""),
                "ticker": str(row.get("ticker") or ""),
                "isin": str(row.get("isin") or ""),
            }

    stocks_by_ticker = {stock.ticker: stock for stock in universe}
    packages: list[XbrlPackage] = []
    seen: set[Path] = set()
    if not root.is_dir():
        raise FileNotFoundError(f"XBRL filings directory not found: {root}")

    for path in sorted(candidate for candidate in root.rglob("*") if candidate.is_file()):
        if not zipfile.is_zipfile(path):
            continue
        if not _has_xbrl_report(path):
            continue
        resolved_path = path.resolve()
        if resolved_path in seen:
            continue
        seen.add(resolved_path)

        metadata = metadata_by_path.get(resolved_path, {})
        ticker = metadata.get("ticker") or _ticker_from_path(resolved_path, root, universe)
        stock = stocks_by_ticker.get(ticker)
        if stock is None:
            raise XbrlExtractionError(
                f"Cannot map XBRL package to a CAC 40 ticker: {resolved_path}"
            )
        supplied_isin = metadata.get("isin")
        if supplied_isin and supplied_isin != stock.isin:
            raise XbrlExtractionError(
                f"Filing ISIN {supplied_isin} does not match {ticker} ISIN {stock.isin}"
            )
        filing_id = metadata.get("filing_id") or _local_filing_id(resolved_path, root)
        if not filing_id:
            raise XbrlExtractionError(f"XBRL package has no filing identifier: {resolved_path}")
        packages.append(
            XbrlPackage(
                path=resolved_path,
                filing_id=filing_id,
                ticker=ticker,
                isin=stock.isin,
            )
        )
    return packages


def _has_xbrl_report(path: Path) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return any(
                name.lower().endswith((".xhtml", ".xhtm", ".html", ".xml"))
                for name in archive.namelist()
            )
    except (OSError, zipfile.BadZipFile) as exc:
        raise XbrlExtractionError(f"Cannot inspect XBRL package {path}: {exc}") from exc


def _ticker_from_path(path: Path, root: Path, universe: list[Stock]) -> str | None:
    stocks_by_ticker = {stock.ticker: stock for stock in universe}
    for parent in path.parents:
        if parent == root.parent:
            break
        if parent.name in stocks_by_ticker:
            return parent.name

    package_label = re.split(
        r"[_\-\s](?:urd|esef|annual)[_\-\s]", path.stem, maxsplit=1, flags=re.IGNORECASE
    )[0]
    normalized_label = _normalize_company_name(package_label)
    matches = [
        stock.ticker
        for stock in universe
        if normalized_label
        in {
            _normalize_company_name(stock.name),
            *(_normalize_company_name(alias) for alias in stock.aliases),
        }
    ]
    return matches[0] if len(matches) == 1 else None


def _normalize_company_name(value: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", ascii_name.casefold())


def _local_filing_id(path: Path, root: Path) -> str:
    return f"LOCAL:{path.relative_to(root).as_posix()}"


class ArelleFactExtractor:
    """Extract transformed XBRL values using Arelle with a strict offline cache."""

    def __init__(self, taxonomy_cache: Path = DEFAULT_TAXONOMY_CACHE) -> None:
        self.taxonomy_cache = taxonomy_cache

    def extract(self, package: XbrlPackage) -> list[FinancialFact]:
        """Load each report entry offline and retain all numeric facts and locators."""
        self.taxonomy_cache.mkdir(parents=True, exist_ok=True)
        controller = Cntlr.Cntlr(
            logFileName="logToBuffer",
            disable_persistent_config=True,
        )
        controller.webCache.cacheDir = str(self.taxonomy_cache.resolve())
        controller.webCache.workOffline = True
        facts: list[FinancialFact] = []
        file_source = None
        try:
            file_source = openFileSource(str(package.path.resolve()), controller)
            entrypoints = filesourceEntrypointFiles(file_source)
            if not entrypoints:
                raise XbrlExtractionError(f"No XBRL report entrypoint found in {package.path}")
            for entrypoint in entrypoints:
                source_path = str(entrypoint["file"])
                file_source.select(source_path)
                model = controller.modelManager.load(file_source, entrypoint=entrypoint)
                try:
                    if model.modelDocument is None:
                        raise XbrlExtractionError(
                            f"Arelle did not load an XBRL document from {source_path}"
                        )
                    io_errors = [
                        error for error in model.errors if str(error).startswith("IOerror")
                    ]
                    if io_errors:
                        raise XbrlExtractionError(
                            "Arelle could not resolve taxonomy resources in offline mode; "
                            f"seed {self.taxonomy_cache} before extraction ({', '.join(io_errors)})"
                        )
                    facts.extend(_numeric_facts_from_model(model, package, source_path))
                finally:
                    model.close()
        finally:
            try:
                if file_source is not None:
                    file_source.close()
            finally:
                controller.close()

        if not facts:
            raise XbrlExtractionError(f"No numeric XBRL facts found in {package.path}")
        return _classify_duplicates(facts)


def _numeric_facts_from_model(
    model: Any,
    package: XbrlPackage,
    entrypoint: str,
) -> list[FinancialFact]:
    facts: list[FinancialFact] = []
    for fact in model.facts:
        if not fact.isNumeric or fact.qname is None:
            continue
        context = fact.context
        dimensions = _context_dimensions(context)
        unit, currency = _unit_details(fact.unit)
        period_type = "unknown"
        period_start = None
        period_end = None
        context_id = None
        if context is not None:
            context_id = context.id
            if context.isInstantPeriod:
                period_type = "instant"
                period_end = context.instantDate
            elif context.isStartEndPeriod:
                period_type = "duration"
                if context.startDatetime is not None:
                    period_start = context.startDatetime.date()
                period_end = context.endDate

        qname = fact.qname
        concept_qname = f"{qname.prefix}:{qname.localName}" if qname.prefix else qname.localName
        namespace = qname.namespaceURI
        if not namespace:
            raise XbrlExtractionError(
                f"Numeric fact {concept_qname} in {package.path} has no taxonomy namespace"
            )
        raw_value = fact.rawValue
        value = _decimal_value(fact.xValue, package.path, concept_qname) if not fact.isNil else None
        source_fact_id = fact.id
        source_index = fact.objectIndex
        line_number = fact.sourceline
        internal_path = _entrypoint_relative_path(package.path, entrypoint)
        locator = (
            f"{package.filing_id}::{package.path.name}!/{internal_path}#line={line_number}"
            f"&fact={source_fact_id or 'no-id'}&index={source_index}"
            f"&context={context_id or 'no-context'}"
        )
        scale = _parse_scale(fact.scale, package.path, concept_qname)
        decimals = str(fact.decimals) if fact.decimals is not None else None
        fact_id = _stable_hash(
            [
                package.filing_id,
                internal_path,
                line_number,
                source_fact_id,
                source_index,
                concept_qname,
                context_id,
                dimensions,
                unit,
                raw_value,
            ]
        )
        duplicate_group_id = _stable_hash(
            [
                package.filing_id,
                concept_qname,
                context_id,
                dimensions,
                unit,
            ]
        )
        source_details = [
            {
                "source_fact_id": source_fact_id,
                "source_index": source_index,
                "source_locator": locator,
                "raw_value": raw_value,
                "source_sign": fact.sign,
                "scale": scale,
                "decimals": decimals,
                "unit_ref": fact.unitID,
                "format": str(fact.format) if fact.format is not None else None,
            }
        ]
        facts.append(
            FinancialFact(
                fact_id=fact_id,
                ticker=package.ticker,
                isin=package.isin,
                period_start=period_start,
                period_end=period_end,
                period_type=period_type,
                metric=None,
                value=value,
                currency=currency,
                unit=unit,
                scale=scale,
                decimals=decimals,
                concept_qname=concept_qname,
                taxonomy_namespace=namespace,
                context_id=context_id,
                dimensions=dimensions,
                raw_value=raw_value,
                source_sign=fact.sign,
                unit_ref=fact.unitID,
                source_filing_id=package.filing_id,
                source_locator=locator,
                extraction_method="Arelle 2.48.1",
                confidence="unreviewed",
                is_nil=bool(fact.isNil),
                source_fact_id=source_fact_id,
                source_fact_ids=[source_fact_id] if source_fact_id else [],
                source_locators=[locator],
                source_details=source_details,
                duplicate_group_id=duplicate_group_id,
            )
        )
    return facts


def _context_dimensions(context: Any) -> dict[str, str]:
    if context is None:
        return {}
    dimensions: dict[str, str] = {}
    for dimension, member in context.qnameDims.items():
        if member.isExplicit and member.memberQname is not None:
            value = member.memberQname.clarkNotation
        elif member.typedMember is not None:
            value = XmlUtil.xmlstring(member.typedMember)
        else:
            value = ""
        dimensions[dimension.clarkNotation] = value
    return dict(sorted(dimensions.items()))


def _unit_details(unit_object: Any) -> tuple[str | None, str | None]:
    if unit_object is None:
        return None, None
    numerator, denominator = unit_object.measures
    numerator_names = [_qname_name(measure) for measure in numerator]
    denominator_names = [_qname_name(measure) for measure in denominator]
    unit = "*".join(numerator_names) or "1"
    if denominator_names:
        unit = f"{unit}/{'*'.join(denominator_names)}"
    currencies = [
        measure.localName for measure in numerator if measure.namespaceURI == ISO4217_NAMESPACE
    ]
    currency = currencies[0] if len(currencies) == 1 else None
    return unit, currency


def _qname_name(qname: Any) -> str:
    return f"{qname.prefix}:{qname.localName}" if qname.prefix else qname.localName


def _decimal_value(value: Any, path: Path, concept_qname: str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        raise XbrlExtractionError(
            f"Arelle returned a float for {concept_qname} in {path}; refusing precision loss"
        )
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise XbrlExtractionError(
            f"Cannot convert Arelle value {value!r} to Decimal for {concept_qname} in {path}"
        ) from exc


def _parse_scale(scale_value: str | None, path: Path, concept_qname: str) -> int | None:
    if scale_value is None:
        return None
    try:
        return int(scale_value)
    except ValueError as exc:
        raise XbrlExtractionError(
            f"Invalid Inline XBRL scale {scale_value!r} for {concept_qname} in {path}"
        ) from exc


def _entrypoint_relative_path(package_path: Path, entrypoint: str) -> str:
    normalized = entrypoint.replace("\\", "/")
    package_text = str(package_path.resolve()).replace("\\", "/")
    if normalized.startswith(package_text):
        return normalized[len(package_text) :].lstrip("/")
    return normalized


def _stable_hash(parts: list[Any]) -> str:
    payload = json.dumps(parts, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _classify_duplicates(facts: list[FinancialFact]) -> list[FinancialFact]:
    grouped: dict[str, list[FinancialFact]] = defaultdict(list)
    for fact in facts:
        if fact.duplicate_group_id:
            grouped[fact.duplicate_group_id].append(fact)

    classified: list[FinancialFact] = []
    for fact in facts:
        group = grouped[fact.duplicate_group_id or ""]
        unique_values = {fact.value for fact in group}
        if len(unique_values) > 1:
            status = "conflicting"
        elif len(group) > 1:
            status = "identical"
        else:
            status = "single"
        classified.append(fact.model_copy(update={"duplicate_status": status}))
    return classified
