"""Raw JSON and idempotent Parquet storage for news metadata."""

import hashlib
import json
import os
import re
import tempfile
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import pandas as pd

from finagent.news.base import NewsItem

NEWS_COLUMNS = (
    "uuid",
    "title",
    "description",
    "url",
    "normalized_url",
    "source",
    "publisher",
    "item_type",
    "language",
    "published_at",
    "fetched_at",
    "date_estimated",
    "entities",
    "tickers",
    "sectors",
    "themes",
    "duplicate_sources",
    "title_hash",
)
TAG_COLUMNS = ("tickers", "sectors", "themes")
TITLE_DEDUPLICATION_WINDOW = timedelta(hours=48)
TRACKING_PARAMETERS = {
    "dclid",
    "fbclid",
    "gclid",
    "igshid",
    "mc_cid",
    "mc_eid",
    "msclkid",
    "ref",
    "ref_src",
}


def normalize_news_url(url: str) -> str:
    """Remove common tracking parameters and normalize the URL host."""
    parsed = urlsplit(url.strip())
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError(f"Invalid news URL: {url!r}")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("News URLs cannot contain user credentials")

    hostname = parsed.hostname.lower()
    if ":" in hostname:
        hostname = f"[{hostname}]"
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Invalid news URL port: {url!r}") from exc
    if port is not None and not (
        (parsed.scheme.lower() == "http" and port == 80)
        or (parsed.scheme.lower() == "https" and port == 443)
    ):
        hostname = f"{hostname}:{port}"

    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMETERS
    ]
    query.sort()
    return urlunsplit(
        (
            parsed.scheme.lower(),
            hostname,
            parsed.path,
            urlencode(query, doseq=True),
            "",
        )
    )


def normalize_news_title_hash(title: str) -> str | None:
    """Hash a normalized title for cross-provider duplicate detection."""
    decomposed = unicodedata.normalize("NFKD", title).casefold()
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    normalized = re.sub(r"[\W_]+", " ", unaccented, flags=re.UNICODE).strip()
    if not normalized:
        return None
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def save_raw_response(
    payload: dict[str, object],
    directory: Path,
    endpoint: str,
) -> Path:
    """Write a response to a unique JSON file without replacing prior raw data."""
    directory.mkdir(parents=True, exist_ok=True)
    safe_endpoint = endpoint.replace("/", "-")
    timestamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S.%fZ")
    path = directory / f"{timestamp}-{safe_endpoint}-{uuid.uuid4().hex}.json"
    with path.open("x", encoding="utf-8", newline="\n") as raw_file:
        json.dump(payload, raw_file, ensure_ascii=False, indent=2)
        raw_file.write("\n")
    return path


def upsert_news(items: list[NewsItem], path: Path) -> int:
    """Keep earliest canonical rows and merge duplicate source attribution."""
    if not items:
        return len(pd.read_parquet(path)) if path.exists() else 0

    incoming = pd.DataFrame([_news_item_to_row(item) for item in items], columns=NEWS_COLUMNS)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = pd.read_parquet(path)
        optional_defaults: dict[str, object] = {
            "publisher": None,
            "item_type": "press",
            "date_estimated": False,
            "tickers": [],
            "sectors": [],
            "themes": [],
            "duplicate_sources": "[]",
        }
        for column, default in optional_defaults.items():
            if column not in existing.columns:
                existing[column] = (
                    [list(default) for _ in range(len(existing))]
                    if isinstance(default, list)
                    else default
                )
        missing_columns = set(NEWS_COLUMNS) - {"title_hash"} - set(existing.columns)
        if missing_columns:
            raise ValueError(
                f"Stored news is missing columns: {', '.join(sorted(missing_columns))}"
            )
        existing["title_hash"] = existing["title"].map(normalize_news_title_hash)
        existing["normalized_url"] = existing["url"].map(normalize_news_url)
        incoming = pd.concat([existing.loc[:, NEWS_COLUMNS], incoming], ignore_index=True)

    incoming["published_at"] = pd.to_datetime(incoming["published_at"], utc=True, errors="raise")
    incoming["fetched_at"] = pd.to_datetime(incoming["fetched_at"], utc=True, errors="raise")
    incoming["entities"] = incoming["entities"].map(_json_list)
    for column in TAG_COLUMNS:
        incoming[column] = incoming[column].map(parse_news_tags)
    incoming["duplicate_sources"] = incoming["duplicate_sources"].map(_json_list)
    rows = incoming.sort_values(
        ["published_at", "fetched_at", "uuid"],
        kind="mergesort",
    ).to_dict(orient="records")
    by_url: list[dict[str, object]] = []
    url_indexes: dict[str, int] = {}
    for row in rows:
        normalized_url = str(row["normalized_url"])
        existing_index = url_indexes.get(normalized_url)
        if existing_index is None:
            row["duplicate_sources"] = _clean_duplicate_sources(
                row["duplicate_sources"],
                str(row["source"]),
            )
            url_indexes[normalized_url] = len(by_url)
            by_url.append(row)
        else:
            _merge_duplicate(by_url[existing_index], row)

    canonical: list[dict[str, object]] = []
    title_anchors: dict[str, list[int]] = {}
    for row in by_url:
        title_hash = row["title_hash"]
        if not isinstance(title_hash, str):
            canonical.append(row)
            continue

        published_at = row["published_at"]
        match_index = next(
            (
                index
                for index in title_anchors.get(title_hash, [])
                if published_at - canonical[index]["published_at"]
                <= pd.Timedelta(TITLE_DEDUPLICATION_WINDOW)
            ),
            None,
        )
        if match_index is None:
            title_anchors.setdefault(title_hash, []).append(len(canonical))
            canonical.append(row)
        else:
            _merge_duplicate(canonical[match_index], row)

    stored = pd.DataFrame(canonical, columns=NEWS_COLUMNS)
    stored["entities"] = stored["entities"].map(
        lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    )
    for column in TAG_COLUMNS:
        stored[column] = stored[column].map(parse_news_tags)
    stored["duplicate_sources"] = stored["duplicate_sources"].map(
        lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    )
    stored = stored.sort_values(["published_at", "uuid"]).reset_index(drop=True)

    handle, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
    )
    os.close(handle)
    temporary_path = Path(temporary_name)
    try:
        stored.to_parquet(temporary_path, index=False)
        os.replace(temporary_path, path)
    finally:
        if temporary_path.exists():
            temporary_path.unlink()
    return len(stored)


def read_news(path: Path) -> pd.DataFrame:
    """Read normalized news metadata from Parquet."""
    return pd.read_parquet(path)


def _news_item_to_row(item: NewsItem) -> dict[str, object]:
    row = item.model_dump(mode="json")
    row["normalized_url"] = normalize_news_url(item.url)
    row["entities"] = json.dumps(row["entities"], ensure_ascii=False, separators=(",", ":"))
    row["duplicate_sources"] = json.dumps(
        row["duplicate_sources"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    row["title_hash"] = normalize_news_title_hash(item.title)
    return row


def _json_list(value: object) -> list[object]:
    decoded = _list_value(value)
    if not isinstance(decoded, list):
        raise TypeError("Stored news list field must contain a JSON array")
    return decoded


def parse_news_tags(value: object) -> list[str]:
    """Parse the stored array of news tags and reject invalid values."""
    decoded = _list_value(value)
    if not isinstance(decoded, list) or not all(isinstance(item, str) for item in decoded):
        raise TypeError("Stored news tag fields must contain arrays of strings")
    return list(dict.fromkeys(decoded))


def _list_value(value: object) -> object:
    if value is None:
        return []
    if isinstance(value, str):
        return json.loads(value)
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    to_list = getattr(value, "tolist", None)
    if callable(to_list):
        return to_list()
    if pd.isna(value):
        return []
    raise TypeError("Stored news list field must contain an array")


def _clean_duplicate_sources(value: object, canonical_source: str) -> list[str]:
    sources = _json_list(value)
    return list(
        dict.fromkeys(
            str(source)
            for source in sources
            if isinstance(source, str) and source and source != canonical_source
        )
    )


def _merge_duplicate(canonical: dict[str, object], duplicate: dict[str, object]) -> None:
    canonical_source = str(canonical["source"])
    merged_sources = _clean_duplicate_sources(
        canonical["duplicate_sources"],
        canonical_source,
    )
    duplicate_source = str(duplicate["source"])
    candidates = [
        duplicate_source,
        *_clean_duplicate_sources(
            duplicate["duplicate_sources"],
            duplicate_source,
        ),
    ]
    canonical["duplicate_sources"] = list(
        dict.fromkeys(
            [*merged_sources, *(source for source in candidates if source != canonical_source)]
        )
    )

    canonical_entities = _json_list(canonical["entities"])
    duplicate_entities = _json_list(duplicate["entities"])
    entities_by_key = {
        (
            entity.get("symbol"),
            entity.get("name"),
            entity.get("sentiment_score"),
        ): entity
        for entity in canonical_entities
        if isinstance(entity, dict)
    }
    for entity in duplicate_entities:
        if isinstance(entity, dict):
            key = (entity.get("symbol"), entity.get("name"), entity.get("sentiment_score"))
            entities_by_key.setdefault(key, entity)
    canonical["entities"] = list(entities_by_key.values())

    for column in TAG_COLUMNS:
        canonical[column] = list(
            dict.fromkeys(
                [*parse_news_tags(canonical[column]), *parse_news_tags(duplicate[column])]
            )
        )

    if not _is_present(canonical.get("publisher")) and _is_present(duplicate.get("publisher")):
        canonical["publisher"] = duplicate["publisher"]
    if duplicate.get("item_type") == "regulatory":
        canonical["item_type"] = "regulatory"
    if not _is_present(canonical.get("description")) and _is_present(duplicate.get("description")):
        canonical["description"] = duplicate["description"]


def _is_present(value: object) -> bool:
    return value is not None and bool(pd.notna(value))
