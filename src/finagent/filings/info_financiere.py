"""Info-Financiere API client for AMF filing metadata and attachments."""

from __future__ import annotations

import hashlib
import json
import logging
import mimetypes
import os
import re
import tempfile
import time
import unicodedata
from datetime import UTC, date, datetime, timedelta
from datetime import time as datetime_time
from pathlib import Path, PurePosixPath
from typing import Any, Self
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from finagent.filings.models import (
    Filing,
    FilingDocType,
    FilingIndexCandidate,
    LicenseAttribution,
)

API_URL = (
    "https://www.info-financiere.gouv.fr/api/explore/v2.1/catalog/datasets/"
    "flux-amf-new-prod/records"
)
DATASET_NAME = "AMF regulated financial information flow (Info-Financiere)"
DEFAULT_RAW_DIRECTORY = Path("data/raw/filings")
DEFAULT_CACHE_PATH = Path("data/state/info_financiere_http_cache.json")
PAGE_SIZE = 100
INDEX_FIELDS = (
    "recordid",
    "identificationsociete_iso_cd_isi",
    "identificationsociete_iso_nom_soc",
    "informationdeposee_inf_tit_inf",
    "type_of_information",
    "subtype_of_information",
    "informationdeposee_inf_dat_emt",
    "uin_dat_mar",
    "uin_idt_uin",
    "identificationdiffuseur_idi_cod_dif",
    "url_de_recuperation",
    "fichierdecontenu_inf_fic_nom",
    "informationdeposee_inf_upg_inf_inf_upg_sts",
    "informationdeposee_inf_upg_inf_inf_upg_rel",
)
logger = logging.getLogger(__name__)


class MissingFilingAttachmentError(RuntimeError):
    """Raised when an AMF filing exists but its attachment URL returns HTTP 404."""

    def __init__(self, filing_id: str, url: str) -> None:
        self.filing_id = filing_id
        self.url = url
        super().__init__(f"Attachment not found for filing {filing_id}: {url}")


class InfoFinanciereProvider:
    """Search the public Info-Financiere index and download supported filings."""

    def __init__(
        self,
        *,
        client: httpx.Client | None = None,
        raw_directory: Path = DEFAULT_RAW_DIRECTORY,
        cache_path: Path | None = DEFAULT_CACHE_PATH,
        ticker_by_isin: dict[str, str] | None = None,
        max_attempts: int = 3,
        retry_delay_seconds: float = 0.5,
        minimum_interval_seconds: float = 0.5,
        cache_fresh_seconds: int = 300,
    ) -> None:
        if max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if retry_delay_seconds < 0 or minimum_interval_seconds < 0:
            raise ValueError("HTTP pacing and retry delays cannot be negative")
        if cache_fresh_seconds < 0:
            raise ValueError("cache_fresh_seconds cannot be negative")

        self.raw_directory = raw_directory
        self.cache_path = cache_path
        self.ticker_by_isin = {
            isin.upper(): ticker for isin, ticker in (ticker_by_isin or {}).items()
        }
        self.max_attempts = max_attempts
        self.retry_delay_seconds = retry_delay_seconds
        self.minimum_interval_seconds = minimum_interval_seconds
        self.cache_fresh_seconds = cache_fresh_seconds
        self._client = client or httpx.Client(timeout=httpx.Timeout(30.0), follow_redirects=True)
        self._owns_client = client is None
        self._last_request_at: float | None = None
        self._cache = self._load_cache()
        self.skipped_type_counts: dict[str, int] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the HTTP client if the provider created it."""
        if self._owns_client:
            self._client.close()

    def search_issuer_candidates(
        self,
        isin: str,
        *,
        limit: int = 20,
    ) -> list[FilingIndexCandidate]:
        """Return recent index candidates for one exact ISIN, without linking by name."""
        normalized_isin = _validate_isin(isin)
        if not 1 <= limit <= PAGE_SIZE:
            raise ValueError(f"limit must be between 1 and {PAGE_SIZE}")
        payload, request_url = self._get_json(
            {
                "limit": limit,
                "order_by": "informationdeposee_inf_dat_emt desc",
                "select": ",".join(INDEX_FIELDS),
                "where": f'identificationsociete_iso_cd_isi="{normalized_isin}"',
            }
        )
        return [_index_candidate(record, request_url) for record in _results(payload, request_url)]

    def list_filings(
        self, isins: list[str], since: date, *, until: date | None = None
    ) -> list[Filing]:
        """Search by exact ISIN/date, filter supported document types, then fetch full records."""
        normalized_isins = list(dict.fromkeys(_validate_isin(isin) for isin in isins))
        if not normalized_isins:
            return []
        if until is not None and until < since:
            raise ValueError("Filing end date cannot be before its start date")
        self.skipped_type_counts = {}
        isin_list = ", ".join(f'"{isin}"' for isin in normalized_isins)
        start = f"{since.isoformat()}T00:00:00"
        end = None
        if until is not None:
            paris = ZoneInfo("Europe/Paris")
            start = datetime.combine(since, datetime_time.min, paris).astimezone(UTC).isoformat()
            end = (
                datetime.combine(until + timedelta(days=1), datetime_time.min, paris)
                .astimezone(UTC)
                .isoformat()
            )
        where = (
            f"identificationsociete_iso_cd_isi IN ({isin_list}) AND "
            f'informationdeposee_inf_dat_emt >= "{start}"'
        )
        if end is not None:
            where += f' AND informationdeposee_inf_dat_emt < "{end}"'
        filings: list[Filing] = []
        offset = 0
        total_count: int | None = None
        while total_count is None or offset < total_count:
            payload, search_url = self._get_json(
                {
                    "limit": PAGE_SIZE,
                    "offset": offset,
                    "order_by": "informationdeposee_inf_dat_emt asc",
                    "select": ",".join(INDEX_FIELDS),
                    "where": where,
                }
            )
            records = _results(payload, search_url)
            raw_total = payload.get("total_count")
            if not isinstance(raw_total, int) or raw_total < 0:
                raise TypeError("Info-Financiere search response must include total_count")
            total_count = raw_total
            if not records:
                break

            for index_record in records:
                candidate = _index_candidate(index_record, search_url)
                if until is not None and candidate.published_at is not None:
                    candidate_date = candidate.published_at.astimezone(
                        ZoneInfo("Europe/Paris")
                    ).date()
                    if not since <= candidate_date <= until:
                        continue
                doc_type = classify_document_type(
                    candidate.title,
                    candidate.information_type,
                    candidate.subtype,
                )
                if doc_type is None:
                    self._count_skipped_type(candidate.information_type, candidate.subtype)
                    continue
                if not index_record.get("url_de_recuperation"):
                    self._count_skipped_type("missing attachment URL", candidate.subtype)
                    logger.warning(
                        "Skipping AMF record %s without an attachment URL",
                        candidate.record_id,
                    )
                    continue

                full_record, metadata_url = self._get_full_record(candidate.record_id)
                filing = self._filing_from_record(
                    full_record,
                    candidate.record_id,
                    metadata_url,
                )
                if filing.isin != candidate.isin:
                    raise ValueError(
                        f"Info-Financiere record {candidate.record_id} changed ISIN "
                        f"from {candidate.isin} to {filing.isin}"
                    )
                filing_date = (
                    filing.published_at.astimezone(ZoneInfo("Europe/Paris")).date()
                    if until is not None
                    else filing.published_at.date()
                )
                if filing_date < since or (until is not None and filing_date > until):
                    continue
                filings.append(filing)

            offset += len(records)

        return filings

    def download(self, filing: Filing) -> Filing:
        """Download the original attachment to a filing-specific raw directory."""
        parsed_url = urlsplit(filing.attachment_url)
        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            raise ValueError(f"Invalid filing attachment URL: {filing.attachment_url!r}")
        original_filename = filing.attachment_filename.replace("\\", "/")
        filename = PurePosixPath(original_filename).name
        if not filename or filename in {".", ".."}:
            raise ValueError("Filing attachment filename must contain a safe basename")

        year = str(filing.published_at.year)
        filing_directory = (
            self.raw_directory
            / filing.source
            / _safe_path_segment(filing.ticker or "unmatched")
            / year
            / _safe_path_segment(filing.filing_id)
        )
        target_path = filing_directory / filename
        if target_path.is_file():
            return self._filing_with_file_metadata(filing, target_path, None)

        response = self._request("GET", filing.attachment_url)
        if response.status_code == 404:
            raise MissingFilingAttachmentError(filing.filing_id, filing.attachment_url)
        if response.status_code == 304:
            raise RuntimeError("Attachment server returned 304 without a local cached file")
        _raise_http_error(response)
        content = response.content
        if not content:
            raise ValueError(f"Filing attachment was empty: {filing.attachment_url}")

        filing_directory.mkdir(parents=True, exist_ok=True)
        handle, temporary_name = tempfile.mkstemp(
            dir=filing_directory,
            prefix=f".{filename}.",
            suffix=".tmp",
        )
        os.close(handle)
        temporary_path = Path(temporary_name)
        try:
            temporary_path.write_bytes(content)
            os.replace(temporary_path, target_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()

        content_type = response.headers.get("content-type", "").split(";", maxsplit=1)[0].strip()
        media_type = content_type or mimetypes.guess_type(filename)[0]
        return self._filing_with_file_metadata(filing, target_path, media_type)

    def _get_full_record(self, record_id: str) -> tuple[dict[str, Any], str]:
        payload, request_url = self._get_json(
            {
                "limit": 1,
                "select": "*",
                "where": f'recordid="{record_id}"',
            }
        )
        records = _results(payload, request_url)
        if len(records) != 1:
            raise ValueError(
                f"Expected one full Info-Financiere record for {record_id}; found {len(records)}"
            )
        return records[0], request_url

    def _filing_from_record(
        self,
        record: dict[str, Any],
        record_id: str,
        metadata_url: str,
    ) -> Filing:
        title = _required_string(record, "informationdeposee_inf_tit_inf", record_id)
        issuer_name = _required_string(record, "identificationsociete_iso_nom_soc", record_id)
        isin = _validate_isin(
            _required_string(record, "identificationsociete_iso_cd_isi", record_id)
        )
        dissemination_code = _required_string(
            record,
            "identificationdiffuseur_idi_cod_dif",
            record_id,
        )
        uin = _required_string(record, "uin_idt_uin", record_id)
        attachment_url = _required_string(record, "url_de_recuperation", record_id)
        attachment_filename = _required_string(
            record,
            "fichierdecontenu_inf_fic_nom",
            record_id,
        )
        information_type = _optional_string(record.get("type_of_information"))
        subtype = _optional_string(record.get("subtype_of_information"))
        doc_type = classify_document_type(title, information_type, subtype)
        if doc_type is None:
            raise ValueError(f"Unsupported filing type returned for record {record_id}")

        published_value = record.get("informationdeposee_inf_dat_emt") or record.get("uin_dat_mar")
        if not isinstance(published_value, str):
            raise TypeError(f"Info-Financiere record {record_id} has no publication date")
        published_at = _parse_datetime(published_value, record_id)
        filename = PurePosixPath(attachment_filename.replace("\\", "/")).name
        file_date = published_at.date()
        return Filing(
            filing_id=f"{dissemination_code}:{uin}",
            record_id=record_id,
            dissemination_code=dissemination_code,
            uin=uin,
            issuer_name=issuer_name,
            isin=isin,
            ticker=self.ticker_by_isin.get(isin),
            doc_type=doc_type,
            subtype=subtype,
            title=title,
            reporting_period=_reporting_period(title),
            published_at=published_at,
            fetched_at=datetime.now(UTC),
            metadata_url=metadata_url,
            attachment_url=attachment_url,
            attachment_filename=attachment_filename,
            media_type=mimetypes.guess_type(filename)[0],
            status=_optional_string(
                _nested_value(record, "informationdeposee_inf_upg_inf_inf_upg_sts")
            ),
            predecessor_id=_optional_string(
                _nested_value(record, "informationdeposee_inf_upg_inf_inf_upg_rel")
            ),
            license_attribution=LicenseAttribution(
                dataset=DATASET_NAME,
                download_url=attachment_url,
                filename=attachment_filename,
                file_date=file_date,
            ),
        )

    def _filing_with_file_metadata(
        self,
        filing: Filing,
        path: Path,
        media_type: str | None,
    ) -> Filing:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return filing.model_copy(
            update={
                "raw_path": path,
                "content_hash": digest,
                "media_type": media_type or filing.media_type,
            }
        )

    def _count_skipped_type(self, information_type: str | None, subtype: str | None) -> None:
        label = " / ".join(part for part in (information_type, subtype) if part) or "unknown"
        self.skipped_type_counts[label] = self.skipped_type_counts.get(label, 0) + 1

    def _get_json(self, params: dict[str, int | str]) -> tuple[dict[str, Any], str]:
        request = self._client.build_request(
            "GET",
            API_URL,
            params=params,
            headers={
                "Accept": "application/json",
                "User-Agent": "finagent/0.1 (AMF public filings metadata client)",
            },
        )
        request_url = str(request.url)
        cached = self._cache.get(request_url)
        if (
            cached
            and self._is_fresh(cached)
            and not (cached.get("etag") or cached.get("last_modified"))
        ):
            body = cached.get("body")
            if isinstance(body, dict):
                return body, request_url

        if cached:
            etag = cached.get("etag")
            last_modified = cached.get("last_modified")
            if isinstance(etag, str):
                request.headers["If-None-Match"] = etag
            if isinstance(last_modified, str):
                request.headers["If-Modified-Since"] = last_modified

        response = self._send_with_retries(request)
        if response.status_code == 304:
            if not cached or not isinstance(cached.get("body"), dict):
                raise RuntimeError("Info-Financiere returned 304 without a cached response")
            self._store_cache(
                request_url,
                cached["body"],
                response.headers.get("etag") or cached.get("etag"),
                response.headers.get("last-modified") or cached.get("last_modified"),
            )
            return cached["body"], request_url

        _raise_http_error(response)
        try:
            body = response.json()
        except ValueError as exc:
            raise ValueError(f"Info-Financiere returned invalid JSON for {request_url}") from exc
        if not isinstance(body, dict):
            raise TypeError("Info-Financiere API response must be a JSON object")
        self._store_cache(
            request_url,
            body,
            response.headers.get("etag"),
            response.headers.get("last-modified"),
        )
        return body, request_url

    def _request(self, method: str, url: str) -> httpx.Response:
        request = self._client.build_request(
            method,
            url,
            headers={
                "Accept": "*/*",
                "User-Agent": "finagent/0.1 (AMF public filings metadata client)",
            },
        )
        return self._send_with_retries(request)

    def _send_with_retries(self, request: httpx.Request) -> httpx.Response:
        retryable_statuses = {408, 425, 429, 500, 502, 503, 504}
        for attempt in range(1, self.max_attempts + 1):
            self._pace_requests()
            try:
                response = self._client.send(request)
            except httpx.RequestError as exc:
                if attempt == self.max_attempts:
                    raise RuntimeError(
                        f"Info-Financiere request failed after {self.max_attempts} attempts"
                    ) from exc
                delay = self.retry_delay_seconds * (2 ** (attempt - 1))
                logger.warning(
                    "Info-Financiere request error %s; retrying in %.1f seconds",
                    type(exc).__name__,
                    delay,
                )
                time.sleep(delay)
                continue
            if response.status_code not in retryable_statuses:
                return response
            if attempt == self.max_attempts:
                _raise_http_error(response)
                return response
            delay = _retry_after_seconds(response) or (
                self.retry_delay_seconds * (2 ** (attempt - 1))
            )
            logger.warning(
                "Info-Financiere returned HTTP %d; retrying in %.1f seconds",
                response.status_code,
                delay,
            )
            response.close()
            time.sleep(delay)
        raise RuntimeError("Info-Financiere retry loop exited unexpectedly")

    def _pace_requests(self) -> None:
        if self._last_request_at is not None:
            elapsed = time.monotonic() - self._last_request_at
            delay = self.minimum_interval_seconds - elapsed
            if delay > 0:
                time.sleep(delay)
        self._last_request_at = time.monotonic()

    def _is_fresh(self, entry: dict[str, Any]) -> bool:
        fetched_at = entry.get("fetched_at")
        if not isinstance(fetched_at, str):
            return False
        try:
            parsed = _parse_datetime(fetched_at, "cache")
        except ValueError:
            return False
        return datetime.now(UTC) - parsed < timedelta(seconds=self.cache_fresh_seconds)

    def _store_cache(
        self,
        url: str,
        body: dict[str, Any],
        etag: str | None,
        last_modified: str | None,
    ) -> None:
        self._cache[url] = {
            "body": body,
            "etag": etag,
            "last_modified": last_modified,
            "fetched_at": datetime.now(UTC).isoformat(),
        }
        if self.cache_path is None:
            return
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary_name = tempfile.mkstemp(
            dir=self.cache_path.parent,
            prefix=f".{self.cache_path.name}.",
            suffix=".tmp",
        )
        os.close(handle)
        temporary_path = Path(temporary_name)
        try:
            with temporary_path.open("w", encoding="utf-8", newline="\n") as cache_file:
                json.dump(self._cache, cache_file, ensure_ascii=False, separators=(",", ":"))
                cache_file.write("\n")
            os.replace(temporary_path, self.cache_path)
        finally:
            if temporary_path.exists():
                temporary_path.unlink()

    def _load_cache(self) -> dict[str, dict[str, Any]]:
        if self.cache_path is None or not self.cache_path.is_file():
            return {}
        with self.cache_path.open(encoding="utf-8") as cache_file:
            payload = json.load(cache_file)
        if not isinstance(payload, dict) or not all(
            isinstance(key, str) and isinstance(value, dict) for key, value in payload.items()
        ):
            raise ValueError(f"Invalid Info-Financiere cache file: {self.cache_path}")
        return payload


def classify_document_type(
    title: str,
    information_type: str | None,
    subtype: str | None,
) -> FilingDocType | None:
    """Map AMF labels to the narrow v1 filing categories."""
    normalized_title = _normalize_text(title)
    if any(
        phrase in normalized_title
        for phrase in (
            "liquidity contract",
            "contrat de liquidite",
            "terms of availability",
            "modalites de mise a disposition",
        )
    ):
        return None
    normalized = _normalize_text(
        " ".join(part for part in (title, information_type, subtype) if part)
    )
    if any(
        phrase in normalized
        for phrase in (
            "universal registration document",
            "document d enregistrement universel",
            "registration document",
            "document de reference",
        )
    ):
        return "registration_document"
    if any(
        phrase in normalized
        for phrase in (
            "half year financial report",
            "half year report",
            "rapport financier semestriel",
            "rapport semestriel",
        )
    ):
        return "half_year_report"
    if any(
        phrase in normalized
        for phrase in (
            "annual financial report",
            "annual report",
            "rapport financier annuel",
            "rapport annuel",
        )
    ):
        return "annual_report"
    if any(
        phrase in normalized
        for phrase in (
            "quarterly financial reporting",
            "information financiere trimestrielle",
            "result",
            "resultat",
            "earnings",
            "chiffre d affaires",
            "revenue",
        )
    ):
        return "results_release"
    return None


def quarterly_reporting_period(text: str) -> tuple[int, int] | None:
    """Identify an unambiguous quarter and year in English or French text."""
    normalized = _normalize_text(text)
    years = set(re.findall(r"\b(?:19[7-9]\d|20\d{2})\b", normalized))
    quarters = {int(value) for value in re.findall(r"\b[qt]\s*([1-4])\b", normalized)}
    for words, quarter in (
        (r"first|premier|premiere|1er|1re", 1),
        (r"second|deuxieme|2eme", 2),
        (r"third|troisieme|3eme", 3),
        (r"fourth|quatrieme|4eme", 4),
    ):
        if re.search(rf"\b(?:{words})\s+(?:quarter|trimestre)\b", normalized):
            quarters.add(quarter)
    if len(years) != 1 or len(quarters) != 1:
        return None
    return int(next(iter(years))), next(iter(quarters))


def _index_candidate(record: dict[str, Any], source_url: str) -> FilingIndexCandidate:
    record_id = _required_string(record, "recordid", source_url)
    date_value = record.get("informationdeposee_inf_dat_emt") or record.get("uin_dat_mar")
    return FilingIndexCandidate(
        record_id=record_id,
        isin=_validate_isin(
            _required_string(record, "identificationsociete_iso_cd_isi", record_id)
        ),
        issuer_name=_required_string(
            record,
            "identificationsociete_iso_nom_soc",
            record_id,
        ),
        title=_optional_string(record.get("informationdeposee_inf_tit_inf")) or "",
        information_type=_optional_string(record.get("type_of_information")),
        subtype=_optional_string(record.get("subtype_of_information")),
        published_at=_parse_datetime(date_value, record_id)
        if isinstance(date_value, str)
        else None,
        uin=_optional_string(record.get("uin_idt_uin")),
        dissemination_code=_optional_string(record.get("identificationdiffuseur_idi_cod_dif")),
        status=_optional_string(
            _nested_value(record, "informationdeposee_inf_upg_inf_inf_upg_sts")
        ),
    )


def _results(payload: dict[str, Any], request_url: str) -> list[dict[str, Any]]:
    records = payload.get("results")
    if not isinstance(records, list) or not all(isinstance(item, dict) for item in records):
        raise TypeError(f"Info-Financiere response must contain results[]: {request_url}")
    return records


def _required_string(record: dict[str, Any], field: str, record_id: str) -> str:
    value = record.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Info-Financiere record {record_id} is missing {field}")
    return value.strip()


def _optional_string(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _nested_value(record: dict[str, Any], field: str) -> object:
    value = record.get(field)
    if value is not None:
        return value
    flattened = field.replace("_inf_upg_inf_inf_", "_inf_upg_inf_")
    return record.get(flattened)


def _parse_datetime(value: str, record_id: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid timestamp in Info-Financiere record {record_id}") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"Naive timestamp in Info-Financiere record {record_id}")
    return parsed.astimezone(UTC)


def _reporting_period(title: str) -> str | None:
    normalized_title = title.strip()
    matches = re.search(
        r"\b(?:(?:FY|Q[1-4]|H[12])\s*)?(20\d{2})(?:\s*(?:Q[1-4]|H[12]))?\b",
        normalized_title,
        flags=re.IGNORECASE,
    )
    return matches.group(0).strip() if matches else None


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value).casefold()
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", without_accents).strip()


def _validate_isin(value: str) -> str:
    normalized = value.strip().upper()
    if not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", normalized):
        raise ValueError(f"Invalid ISIN: {value!r}")
    return normalized


def _safe_path_segment(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", value).strip("._")
    if not safe:
        raise ValueError("Filing path component cannot be empty")
    return safe


def _retry_after_seconds(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _raise_http_error(response: httpx.Response) -> None:
    try:
        response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(
            f"Info-Financiere returned HTTP {response.status_code} for {response.url}"
        ) from exc
