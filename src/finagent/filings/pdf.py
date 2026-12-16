"""Page-aware text extraction and chunking for digital PDFs."""

import re
from pathlib import Path
from typing import Literal

import pymupdf
from pydantic import BaseModel, ConfigDict

from finagent.filings.models import Filing, FilingPageChunk

MAX_CHUNK_CHARACTERS = 4_000
LOW_TEXT_CHARACTER_THRESHOLD = 40
_EXPLICIT_PAGE_LABEL = re.compile(
    r"\b(?:page|p\.)\s*[:#]?\s*\d{1,4}\s*(?:/\s*\d{1,4}|of\s+\d{1,4}|sur\s+\d{1,4})?",
    re.IGNORECASE,
)
_FRACTIONAL_PAGE_LABEL = re.compile(r"(?<!\d)\d{1,4}\s*/\s*\d{1,4}(?!\d)")


class ExtractedPdfPage(BaseModel):
    """Text and extraction facts for one physical PDF page."""

    model_config = ConfigDict(frozen=True)

    page_number: int
    page_label: str | None
    text: str
    extractor: Literal["PyMuPDF"] = "PyMuPDF"
    extractor_version: str
    extraction_status: Literal["ok", "low_text"]


class ExtractedPdfTable(BaseModel):
    """Unverified table cells and their position on a physical PDF page."""

    model_config = ConfigDict(frozen=True)

    bbox: tuple[float, float, float, float]
    header: list[str | None]
    external_header: bool
    rows: list[list[str | None]]


class PdfPageInspection(BaseModel):
    """Page text and table detection, without changing indexed text."""

    model_config = ConfigDict(frozen=True)

    page: ExtractedPdfPage
    tables: list[ExtractedPdfTable]


def inspect_pdf_page(path: Path, page_number: int) -> PdfPageInspection:
    """Inspect one PDF page locally; detected table cells require source verification."""
    if not path.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")
    if page_number < 1:
        raise ValueError("Page numbers start at 1")
    with pymupdf.open(path) as document:
        if page_number > len(document):
            raise ValueError(f"Page {page_number} exceeds the document's {len(document)} pages")
        page = document[page_number - 1]
        text = page.get_text("text", sort=True).strip()
        non_whitespace_count = sum(not character.isspace() for character in text)
        extracted = ExtractedPdfPage(
            page_number=page_number,
            page_label=_page_label(text),
            text=text,
            extractor_version=pymupdf.VersionBind,
            extraction_status=(
                "low_text" if non_whitespace_count < LOW_TEXT_CHARACTER_THRESHOLD else "ok"
            ),
        )
        found = page.find_tables()
        if found is None:
            raise RuntimeError(f"Table detection failed on page {page_number}")
        tables = [
            ExtractedPdfTable(
                bbox=tuple(table.bbox),
                header=table.header.names,
                external_header=table.header.external,
                rows=table.extract(),
            )
            for table in found.tables
        ]
    return PdfPageInspection(page=extracted, tables=tables)


def extract_pdf_pages(path: Path) -> list[ExtractedPdfPage]:
    """Extract text from each physical page without attempting OCR or table recovery."""
    if not path.is_file():
        raise FileNotFoundError(f"PDF not found: {path}")
    pages: list[ExtractedPdfPage] = []
    with pymupdf.open(path) as document:
        for index, page in enumerate(document, start=1):
            text = page.get_text("text", sort=True).strip()
            non_whitespace_count = sum(not character.isspace() for character in text)
            pages.append(
                ExtractedPdfPage(
                    page_number=index,
                    page_label=_page_label(text),
                    text=text,
                    extractor_version=pymupdf.VersionBind,
                    extraction_status=(
                        "low_text" if non_whitespace_count < LOW_TEXT_CHARACTER_THRESHOLD else "ok"
                    ),
                )
            )
    return pages


def chunk_filing_pages(
    filing: Filing,
    pages: list[ExtractedPdfPage],
    *,
    max_characters: int = MAX_CHUNK_CHARACTERS,
) -> list[FilingPageChunk]:
    """Attach filing provenance to page text, splitting long pages at paragraph boundaries."""
    if max_characters < 1:
        raise ValueError("max_characters must be at least 1")
    if filing.content_hash is None:
        raise ValueError("Filing content_hash is required before chunking")

    chunks: list[FilingPageChunk] = []
    for page in pages:
        text_chunks = _split_page_text(page.text, max_characters) or [""]
        section_title = _section_title(page.text)
        for chunk_index, text in enumerate(text_chunks):
            chunks.append(
                FilingPageChunk(
                    filing_id=filing.filing_id,
                    ticker=filing.ticker or "unmatched",
                    doc_type=filing.doc_type,
                    reporting_period=filing.reporting_period,
                    published_at=filing.published_at,
                    page_number=page.page_number,
                    page_label=page.page_label,
                    chunk_index=chunk_index,
                    text=text,
                    source_url=filing.attachment_url,
                    content_hash=filing.content_hash,
                    extractor=page.extractor,
                    extractor_version=page.extractor_version,
                    extraction_status=page.extraction_status,
                    section_title=section_title,
                )
            )
        table_chunks = _extract_table_chunks(
            filing.raw_path,
            page.page_number,
            filing,
            section_title,
            max_characters,
        )
        next_index = len(text_chunks)
        for table_index, (table_title, structured_text) in enumerate(table_chunks):
            chunks.append(
                FilingPageChunk(
                    filing_id=filing.filing_id,
                    ticker=filing.ticker or "unmatched",
                    doc_type=filing.doc_type,
                    reporting_period=filing.reporting_period,
                    published_at=filing.published_at,
                    page_number=page.page_number,
                    page_label=page.page_label,
                    chunk_index=next_index + table_index,
                    text=structured_text,
                    source_url=filing.attachment_url,
                    content_hash=filing.content_hash,
                    extractor="PyMuPDF",
                    extractor_version=page.extractor_version,
                    extraction_status=page.extraction_status,
                    section_title=section_title,
                    table_title=table_title,
                    structured_text=structured_text,
                )
            )
    return chunks


def _page_label(text: str) -> str | None:
    for line in text.splitlines():
        match = _EXPLICIT_PAGE_LABEL.search(line)
        if match:
            return re.sub(r"\s+", " ", match.group(0)).strip()
    for line in text.splitlines():
        match = _FRACTIONAL_PAGE_LABEL.fullmatch(line.strip())
        if match:
            return re.sub(r"\s+", "", match.group(0))
    return None


def _section_title(text: str) -> str | None:
    for line in text.splitlines():
        title = re.sub(r"\s+", " ", line).strip(" :-")
        if not title or len(title) > 120:
            continue
        if title.isupper() and any(character.isalpha() for character in title):
            return title[:120]
    return None


def _extract_table_chunks(
    raw_path: Path | None,
    page_number: int,
    filing: Filing,
    section_title: str | None,
    max_characters: int,
) -> list[tuple[str, str]]:
    if raw_path is None or not raw_path.is_file():
        return []
    try:
        with pymupdf.open(raw_path) as document:
            if page_number > len(document):
                return []
            found = document[page_number - 1].find_tables()
    except (OSError, pymupdf.FileDataError):
        return []
    if found is None:
        return []

    table_chunks: list[tuple[str, str]] = []
    for table_index, table in enumerate(found.tables, start=1):
        headers = list(table.header.names)
        header_names = [name or "" for name in headers]
        rows = table.extract()
        table_title = f"Table {table_index}"
        if section_title:
            table_title = f"{section_title} - Table {table_index}"
        lines = [
            f"Company: {filing.issuer_name}",
            f"Period: {filing.reporting_period or 'Not identified'}",
            f"Table: {table_title}",
        ]
        if header_names:
            lines.append("Columns: " + " | ".join(header_names))
        for row in rows:
            values = [str(value).strip() if value is not None else "" for value in row]
            if values:
                lines.append("Row: " + " | ".join(values))
        structured = "\n".join(lines)
        pieces = _split_structured_table(structured, max_characters)
        for part_index, piece in enumerate(pieces):
            title = table_title if len(pieces) == 1 else f"{table_title} (part {part_index + 1})"
            table_chunks.append((title, piece))
    return table_chunks


def _split_structured_table(text: str, max_characters: int) -> list[str]:
    if len(text) <= max_characters:
        return [text]
    pieces: list[str] = []
    current = ""
    for line in text.splitlines():
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) <= max_characters:
            current = candidate
            continue
        if current:
            pieces.append(current)
        current = line[:max_characters]
    if current:
        pieces.append(current)
    return pieces or [text[:max_characters]]


def _split_page_text(text: str, max_characters: int) -> list[str]:
    paragraphs = [
        paragraph.strip() for paragraph in re.split(r"\n\s*\n", text) if paragraph.strip()
    ]
    pieces: list[str] = []
    for paragraph in paragraphs:
        pieces.extend(_split_long_paragraph(paragraph, max_characters))

    chunks: list[str] = []
    current = ""
    for piece in pieces:
        candidate = f"{current}\n\n{piece}" if current else piece
        if len(candidate) <= max_characters:
            current = candidate
            continue
        if current:
            chunks.append(current)
        current = piece
    if current:
        chunks.append(current)
    return chunks


def _split_long_paragraph(paragraph: str, max_characters: int) -> list[str]:
    result: list[str] = []
    remaining = paragraph
    while len(remaining) > max_characters:
        split_at = remaining.rfind(" ", 0, max_characters + 1)
        if split_at <= 0:
            split_at = max_characters
        result.append(remaining[:split_at].strip())
        remaining = remaining[split_at:].strip()
    if remaining:
        result.append(remaining)
    return result
