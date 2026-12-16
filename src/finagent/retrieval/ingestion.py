"""Build the local retrieval corpus from filings, news and staged reports."""

import hashlib
import json
import re
import zipfile
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from time import perf_counter

import pandas as pd
import pymupdf

from finagent.retrieval.chunker import (
    chunk_text,
    detect_language,
    is_boilerplate_candidate,
    is_low_text,
)
from finagent.retrieval.models import ChunkSource, RetrievalChunk

RESULT_PDF_META = {
    "air_liquide_earnings_h1_2025.pdf": ("AI.PA", "FR0000120073"),
    "bnp_paribas_earnings_q3_2025.pdf": ("BNP.PA", "FR0000131104"),
    "lvmh_earnings_h1_2025.pdf": ("MC.PA", "FR0000121014"),
    "sanofi_earnings_q2_2025.pdf": ("SAN.PA", "FR0000120578"),
    "totalenergies_earnings_q4_2025.pdf": ("TTE.PA", "FR0000120271"),
}

ESEF_META = {
    "air_liquide_urd_2025.xbri": ("AI.PA", "FR0000120073"),
    "bnp_paribas_urd_2025.zip": ("BNP.PA", "FR0000131104"),
    "lvmh_urd_2025.xbri": ("MC.PA", "FR0000121014"),
    "sanofi_urd_2025.zip": ("SAN.PA", "FR0000120578"),
    "totalenergies_urd_2025.zip": ("TTE.PA", "FR0000120271"),
}


class _XhtmlTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.heading_depth = 0
        self._ignored_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style"}:
            self._ignored_depth += 1
            return
        if self._ignored_depth:
            return
        if tag in {"h1", "h2", "h3", "h4", "title"}:
            self.heading_depth += 1
            self.parts.append("\n")
        elif tag in {"p", "br", "tr", "li", "th", "td", "table"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"}:
            self._ignored_depth = max(0, self._ignored_depth - 1)
            return
        if self._ignored_depth:
            return
        if tag in {"h1", "h2", "h3", "h4", "title"}:
            self.heading_depth = max(0, self.heading_depth - 1)
            self.parts.append("\n")
        elif tag in {"p", "tr", "li", "table"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._ignored_depth:
            return
        value = re.sub(r"\s+", " ", data)
        if value.strip():
            self.parts.append(value.strip())


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_full_corpus(
    root: Path,
    *,
    filing_ids: set[str] | None = None,
    news_ids: set[str] | None = None,
    include_staged: bool = True,
) -> tuple[list[RetrievalChunk], list[ChunkSource]]:
    """Build the full corpus or restrict indexing to selected stored source IDs."""
    chunks: dict[str, RetrievalChunk] = {}
    sources: dict[tuple[str, str, str], ChunkSource] = {}

    filings_path = root / "data/parquet/filings.parquet"
    filing_chunks_path = root / "data/parquet/filing_chunks.parquet"
    if filing_chunks_path.is_file():
        filing_chunks = pd.read_parquet(filing_chunks_path).fillna({"text": ""})
        if filing_ids is not None:
            filing_chunks = filing_chunks.loc[
                filing_chunks["filing_id"].astype(str).isin(filing_ids)
            ]
        filings = pd.read_parquet(filings_path) if filings_path.is_file() else pd.DataFrame()
        filing_by_id = filings.set_index("filing_id").to_dict(orient="index")
        for row in filing_chunks.itertuples(index=False):
            filing = filing_by_id.get(row.filing_id, {})
            source_url = (
                _optional_str(row.source_url) or _optional_str(filing.get("attachment_url")) or ""
            )
            attachment_hash = str(row.content_hash or filing.get("content_hash") or "")
            isin = _optional_str(filing.get("isin"))
            ticker_value = getattr(row, "ticker", None)
            ticker = _optional_str(ticker_value) or _optional_str(filing.get("ticker"))
            published_at = _aware(row.published_at)
            parent_id = f"{row.filing_id}#p{int(row.page_number)}#c{int(row.chunk_index)}"
            for part_index, passage in enumerate(chunk_text(str(row.text))):
                passage_hash = sha256_text(passage)
                section_title = _optional_str(getattr(row, "section_title", None))
                table_title = _optional_str(getattr(row, "table_title", None))
                structured_text = _optional_str(getattr(row, "structured_text", None))
                parent_context = (
                    "\n".join(
                        value
                        for value in (
                            section_title,
                            table_title,
                            _optional_str(row.reporting_period),
                        )
                        if value
                    )
                    or None
                )
                contextual_passage = "\n".join(
                    value
                    for value in (
                        parent_context,
                        structured_text if structured_text else passage,
                    )
                    if value
                )
                identity = f"{attachment_hash}|p{int(row.page_number)}|part={part_index}|{sha256_text(contextual_passage)}"
                chunk_id = f"chunk:{sha256_text(identity)}"
                existing = chunks.get(chunk_id)
                if existing:
                    parents = list(existing.parent_chunk_ids)
                    if parent_id not in parents:
                        parents.append(parent_id)
                        chunks[chunk_id] = existing.model_copy(update={"parent_chunk_ids": parents})
                else:
                    chunks[chunk_id] = RetrievalChunk(
                        chunk_id=chunk_id,
                        parent_chunk_ids=[parent_id],
                        source_type="filing",
                        ticker=ticker,
                        isin=_optional_str(isin),
                        doc_type=str(row.doc_type),
                        published_at=published_at,
                        reporting_period=_optional_str(row.reporting_period),
                        language=detect_language(passage),
                        page_number=int(row.page_number),
                        page_label=_optional_str(row.page_label),
                        source_url=source_url,
                        source_locator=f"{row.filing_id}#p{int(row.page_number)}",
                        attachment_hash=attachment_hash or None,
                        chunk_content_hash=sha256_text(contextual_passage),
                        text=contextual_passage,
                        low_text=is_low_text(passage),
                        is_boilerplate_candidate=is_boilerplate_candidate(passage),
                        section_title=section_title,
                        parent_context=parent_context,
                    )
                source_key = (
                    chunk_id,
                    str(row.filing_id),
                    f"{row.filing_id}#p{int(row.page_number)}",
                )
                sources[source_key] = ChunkSource(
                    chunk_id=chunk_id,
                    source_record_id=str(row.filing_id),
                    ticker=ticker,
                    isin=_optional_str(isin),
                    doc_type=str(row.doc_type),
                    published_at=published_at,
                    source_url=source_url,
                    source_locator=f"{row.filing_id}#p{int(row.page_number)}",
                )

    news_path = root / "data/parquet/news.parquet"
    if news_path.is_file():
        news = pd.read_parquet(news_path)
        if news_ids is not None:
            news = news.loc[news["uuid"].astype(str).isin(news_ids)]
        for row in news.itertuples(index=False):
            text = "\n".join(
                value
                for value in (str(row.title), str(row.description))
                if value and value != "nan"
            )
            published_at = _aware(row.published_at)
            tickers = _string_list(row.tickers)
            for part_index, passage in enumerate(chunk_text(text)):
                passage_hash = sha256_text(passage)
                base = f"news:{row.uuid}|part={part_index}|{passage_hash}"
                chunk_id = f"chunk:{sha256_text(base)}"
                parent_id = f"news:{row.uuid}:0"
                chunks[chunk_id] = RetrievalChunk(
                    chunk_id=chunk_id,
                    parent_chunk_ids=[parent_id],
                    source_type="news",
                    ticker=tickers[0] if len(tickers) == 1 else None,
                    isin=None,
                    doc_type=str(row.item_type),
                    published_at=published_at,
                    reporting_period=None,
                    language=_optional_str(row.language) or detect_language(passage),
                    page_number=None,
                    page_label=None,
                    source_url=str(row.url),
                    source_locator=f"news:{row.uuid}:0",
                    attachment_hash=None,
                    chunk_content_hash=passage_hash,
                    text=passage,
                    low_text=is_low_text(passage),
                    is_boilerplate_candidate=is_boilerplate_candidate(passage),
                )
                for ticker in tickers:
                    source_key = (chunk_id, f"{row.uuid}:{ticker}", str(row.url))
                    sources[source_key] = ChunkSource(
                        chunk_id=chunk_id,
                        source_record_id=f"news:{row.uuid}",
                        ticker=ticker,
                        isin=None,
                        doc_type=str(row.item_type),
                        published_at=published_at,
                        source_url=str(row.url),
                        source_locator=f"news:{row.uuid}:0",
                    )
                if not tickers:
                    source_key = (chunk_id, str(row.uuid), str(row.url))
                    sources[source_key] = ChunkSource(
                        chunk_id=chunk_id,
                        source_record_id=f"news:{row.uuid}",
                        ticker=None,
                        isin=None,
                        doc_type=str(row.item_type),
                        published_at=published_at,
                        source_url=str(row.url),
                        source_locator=f"news:{row.uuid}:0",
                    )

    if not include_staged:
        return list(chunks.values()), list(sources.values())

    raw_filings = root / "data/raw/filings"
    for pdf_path in sorted(raw_filings.glob("*earnings*.pdf")):
        meta = RESULT_PDF_META.get(pdf_path.name)
        if meta is None:
            continue
        ticker, isin = meta
        pages = _extract_pdf_pages(pdf_path)
        for page_number, text in pages:
            page_id = f"results_pdf:{pdf_path.name}#p{page_number}"
            for part_index, passage in enumerate(chunk_text(text)):
                passage_hash = sha256_text(passage)
                chunk_id = f"chunk:{sha256_text(pdf_path.name + '|p' + str(page_number) + '|' + str(part_index) + '|' + passage_hash)}"
                chunks[chunk_id] = RetrievalChunk(
                    chunk_id=chunk_id,
                    parent_chunk_ids=[page_id],
                    source_type="results_pdf",
                    ticker=ticker,
                    isin=isin,
                    doc_type="results_release",
                    published_at=None,
                    reporting_period="H1 2025" if "h1" in pdf_path.name else "FY2025",
                    language=detect_language(passage),
                    page_number=page_number,
                    page_label=None,
                    source_url=pdf_path.as_uri(),
                    source_locator=page_id,
                    attachment_hash=_file_hash(pdf_path),
                    chunk_content_hash=passage_hash,
                    text=passage,
                    low_text=is_low_text(passage),
                    is_boilerplate_candidate=is_boilerplate_candidate(passage),
                )
                sources[(chunk_id, pdf_path.name, page_id)] = ChunkSource(
                    chunk_id=chunk_id,
                    source_record_id=pdf_path.name,
                    ticker=ticker,
                    isin=isin,
                    doc_type="results_release",
                    published_at=None,
                    source_url=pdf_path.as_uri(),
                    source_locator=page_id,
                )

    for package_name, (ticker, isin) in ESEF_META.items():
        package = raw_filings / package_name
        if not package.is_file():
            continue
        main_name, main_text = _extract_esef_main_text(package)
        section = main_name or package.name
        for part_index, passage in enumerate(chunk_text(main_text)):
            passage_hash = sha256_text(passage)
            page_id = f"{package.name}#{main_name}#part{part_index}"
            chunk_id = f"chunk:{sha256_text(package.name + '#' + section + '#' + str(part_index) + '#' + passage_hash)}"
            chunks[chunk_id] = RetrievalChunk(
                chunk_id=chunk_id,
                parent_chunk_ids=[page_id],
                source_type="annual_report_esef",
                ticker=ticker,
                isin=isin,
                doc_type="annual_report",
                published_at=None,
                reporting_period="FY2025",
                language=detect_language(passage),
                page_number=None,
                page_label=main_name,
                source_url=package.as_uri(),
                source_locator=page_id,
                attachment_hash=_file_hash(package),
                chunk_content_hash=passage_hash,
                text=passage,
                low_text=is_low_text(passage),
                is_boilerplate_candidate=is_boilerplate_candidate(passage),
            )
            sources[(chunk_id, package.name, page_id)] = ChunkSource(
                chunk_id=chunk_id,
                source_record_id=package.name,
                ticker=ticker,
                isin=isin,
                doc_type="annual_report",
                published_at=None,
                source_url=package.as_uri(),
                source_locator=page_id,
            )

    return list(chunks.values()), list(sources.values())


def build_deferred_esef_corpus(
    root: Path,
    *,
    existing_source_record_ids: set[str] | None = None,
) -> tuple[list[RetrievalChunk], list[ChunkSource], list[dict[str, object]], float]:
    """Incrementally add deferred ESEF XHTML packages; never silently drop failures."""

    started = perf_counter()
    existing_ids = existing_source_record_ids or set()
    filings_path = root / "data/parquet/filings.parquet"
    if not filings_path.is_file():
        return (
            [],
            [],
            [
                {
                    "filing_id": "n/a",
                    "ticker": "n/a",
                    "status": "failure",
                    "detail": "filings.parquet is missing",
                }
            ],
            perf_counter() - started,
        )

    filings = pd.read_parquet(filings_path)
    deferred = filings.loc[filings["extraction_status"].astype(str).eq("deferred")]
    chunks: dict[str, RetrievalChunk] = {}
    sources: dict[tuple[str, str, str], ChunkSource] = {}
    reports: list[dict[str, object]] = []

    existing_sources = pd.DataFrame()
    existing_chunks = pd.DataFrame()
    if existing_ids:
        sources_path = root / "data/parquet/chunk_sources.parquet"
        chunks_path = root / "data/parquet/retrieval_chunks.parquet"
        if sources_path.is_file():
            existing_sources = pd.read_parquet(sources_path)
        if chunks_path.is_file():
            existing_chunks = pd.read_parquet(chunks_path)

    packages: dict[str, list[object]] = {}
    for row in deferred.itertuples(index=False):
        filing_id = str(row.filing_id)
        if filing_id in existing_ids:
            raw_path = Path(str(row.raw_path))
            esef, _, detail = _inspect_esef_package(raw_path)
            if not esef:
                names_detail = detail or "non-ESEF/SEC inline-XBRL package"
                reports.append(
                    {
                        "filing_id": filing_id,
                        "ticker": _optional_str(row.ticker) or "unknown",
                        "status": "non_esef_skipped",
                        "detail": names_detail,
                        "text_length": 0,
                        "passages": 0,
                        "main_report": None,
                    }
                )
                continue
            alias_rows = pd.DataFrame()
            if "source_record_id" in existing_sources.columns:
                alias_rows = existing_sources.loc[
                    existing_sources["source_record_id"].astype(str).eq(filing_id)
                ]
            chunk_ids = (
                set(alias_rows["chunk_id"].dropna().astype(str)) if not alias_rows.empty else set()
            )
            existing_for_filing = pd.DataFrame()
            if "chunk_id" in existing_chunks.columns and chunk_ids:
                existing_for_filing = existing_chunks.loc[
                    existing_chunks["chunk_id"].astype(str).isin(chunk_ids)
                ]
            text_length = (
                int(existing_for_filing["text"].fillna("").map(len).sum())
                if "text" in existing_for_filing.columns
                else 0
            )
            main_locator = (
                str(alias_rows.iloc[0]["source_locator"])
                if not alias_rows.empty
                else "already indexed"
            )
            reports.append(
                {
                    "filing_id": filing_id,
                    "ticker": _optional_str(row.ticker) or "unknown",
                    "status": "already_indexed",
                    "detail": main_locator,
                    "text_length": text_length,
                    "passages": len(existing_for_filing),
                    "main_report": main_locator,
                }
            )
            continue
        raw_path = Path(str(row.raw_path))
        if not raw_path.is_file():
            reports.append(
                {
                    "filing_id": filing_id,
                    "ticker": _optional_str(row.ticker) or "unknown",
                    "status": "failure",
                    "detail": f"missing raw package: {raw_path}",
                }
            )
            continue
        try:
            package_hash = _file_hash(raw_path)
        except OSError as exc:
            reports.append(
                {
                    "filing_id": filing_id,
                    "ticker": _optional_str(row.ticker) or "unknown",
                    "status": "failure",
                    "detail": f"could not hash package: {exc}",
                }
            )
            continue
        packages.setdefault(package_hash, []).append(row)

    for package_hash, rows in sorted(packages.items()):
        first = rows[0]
        raw_path = Path(str(first.raw_path))
        esef, names, detail = _inspect_esef_package(raw_path)
        if not esef:
            names_detail = ", ".join(names[:12]) if names else "empty archive"
            for row in rows:
                reports.append(
                    {
                        "filing_id": str(row.filing_id),
                        "ticker": _optional_str(row.ticker) or "unknown",
                        "status": "non_esef_skipped",
                        "detail": detail or f"non-ESEF ZIP; contents: {names_detail}",
                        "text_length": 0,
                        "passages": 0,
                        "main_report": None,
                    }
                )
            continue

        try:
            main_name, main_text = _extract_esef_main_text(raw_path)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            for row in rows:
                reports.append(
                    {
                        "filing_id": str(row.filing_id),
                        "ticker": _optional_str(row.ticker) or "unknown",
                        "status": "failure",
                        "detail": f"{type(exc).__name__}: {exc}",
                        "text_length": 0,
                        "passages": 0,
                        "main_report": None,
                    }
                )
            continue

        passages = chunk_text(main_text)
        for part_index, passage in enumerate(passages):
            passage_hash = sha256_text(passage)
            page_id = f"{raw_path.name}#{main_name or 'main'}#part{part_index}"
            identity = (
                package_hash
                + "#"
                + (main_name or raw_path.name)
                + "#"
                + str(part_index)
                + "#"
                + passage_hash
            )
            chunk_id = f"chunk:{sha256_text(identity)}"
            chunks[chunk_id] = RetrievalChunk(
                chunk_id=chunk_id,
                parent_chunk_ids=[page_id],
                source_type="annual_report_esef",
                ticker=_optional_str(first.ticker),
                isin=_optional_str(first.isin),
                doc_type="annual_report",
                published_at=_aware(first.published_at),
                reporting_period=_optional_str(first.reporting_period),
                language=detect_language(passage),
                page_number=None,
                page_label=main_name,
                source_url=_optional_str(first.attachment_url) or raw_path.as_uri(),
                source_locator=page_id,
                attachment_hash=package_hash,
                chunk_content_hash=passage_hash,
                text=passage,
                low_text=is_low_text(passage),
                is_boilerplate_candidate=is_boilerplate_candidate(passage),
            )
            for row in rows:
                filing_id = str(row.filing_id)
                alias_locator = f"{filing_id}#{main_name or 'main'}#part{part_index}"
                sources[(chunk_id, filing_id, alias_locator)] = ChunkSource(
                    chunk_id=chunk_id,
                    source_record_id=filing_id,
                    ticker=_optional_str(row.ticker),
                    isin=_optional_str(row.isin),
                    doc_type="annual_report",
                    published_at=_aware(row.published_at),
                    source_url=_optional_str(row.attachment_url) or raw_path.as_uri(),
                    source_locator=alias_locator,
                )

        for row in rows:
            reports.append(
                {
                    "filing_id": str(row.filing_id),
                    "ticker": _optional_str(row.ticker) or "unknown",
                    "status": "indexed",
                    "detail": main_name or "main report",
                    "text_length": len(main_text),
                    "passages": len(passages),
                    "main_report": main_name,
                }
            )

    elapsed = perf_counter() - started
    return list(chunks.values()), list(sources.values()), reports, elapsed


def _inspect_esef_package(package: Path) -> tuple[bool, list[str], str]:
    """Return (is_esef, archive names, failure/detail)."""

    if not package.is_file():
        return False, [], "missing package"
    try:
        with zipfile.ZipFile(package) as archive:
            names = archive.namelist()
            html_names = [
                name for name in names if name.lower().endswith((".xhtml", ".html", ".htm"))
            ]
            if not html_names:
                return False, names, "ZIP has no XHTML/HTML report"
            for name in html_names:
                try:
                    raw = archive.read(name)
                except (KeyError, OSError):
                    continue
                lower = raw[:2_000_000].lower()
                if b"http://xbrl.sec.gov" in lower or b"https://xbrl.sec.gov" in lower:
                    return False, names, "SEC inline-XBRL / US-GAAP HTML, not ESEF"
                if b"fasb.org" in lower:
                    return False, names, "US-GAAP/FASB HTML, not ESEF"
                if (
                    b"<ix:" in lower
                    or b"ix:nonfraction" in lower
                    or b"xmlns:ix=" in lower
                    or b"meta-inf/" in ("\n".join(names).lower()).encode("ascii", "ignore")
                ):
                    return True, names, ""
            return False, names, "No inline-XBRL ix namespace/tags found"
    except zipfile.BadZipFile as exc:
        return False, [], f"Bad ZIP: {exc}"


def inspect_esef_package(package: Path) -> tuple[bool, list[str], str]:
    """Public wrapper for package classification."""

    return _inspect_esef_package(package)


def _aware(value: object) -> datetime | None:
    if value is None or pd.isna(value):
        return None
    parsed = pd.to_datetime(value, utc=True, errors="raise")
    return parsed.to_pydatetime()


def _optional_str(value: object) -> str | None:
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _string_list(value: object) -> list[str]:
    if value is None:
        return []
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
            parsed = json.loads(value)
            if isinstance(parsed, list):
                return [str(item) for item in parsed]
        except json.JSONDecodeError:
            pass
    return []


def _extract_pdf_pages(path: Path) -> list[tuple[int, str]]:
    pages: list[tuple[int, str]] = []
    with pymupdf.open(path) as document:
        for index, page in enumerate(document, start=1):
            pages.append((index, page.get_text("text", sort=True).strip()))
    return pages


def _extract_esef_main_text(package: Path) -> tuple[str | None, str]:
    if package.read_bytes()[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(package) as archive:
            names = [
                name
                for name in archive.namelist()
                if name.lower().endswith((".xhtml", ".html", ".htm"))
            ]
            main_name = next(
                (name for name in names if "report" in name.lower() or "document" in name.lower()),
                names[0] if names else None,
            )
            if main_name is None:
                return None, ""
            raw = archive.read(main_name).decode("utf-8", "replace")
    else:
        raw = package.read_text(encoding="utf-8", errors="replace")
        main_name = package.name
    parser = _XhtmlTextParser()
    parser.feed(raw)
    lines = [line.strip() for line in "".join(parser.parts).splitlines() if line.strip()]
    return main_name, "\n".join(lines)


def _file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()
