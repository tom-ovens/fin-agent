"""Raw JSON and idempotent Parquet storage for news metadata."""

import hashlib
import json
import os
import re
import tempfile
import unicodedata
import uuid
from datetime import UTC, datetime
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
    "language",
    "published_at",
    "fetched_at",
    "entities",
    "title_hash",
)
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
    normalized = unicodedata.normalize("NFKC", title).casefold()
    normalized = normalized.replace("’", "'").replace("‘", "'")
    normalized = re.sub(r"[^\w]+", " ", normalized, flags=re.UNICODE).strip()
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
    """Idempotently upsert by normalized URL and title hash; return the row count."""
    if not items:
        return len(pd.read_parquet(path)) if path.exists() else 0

    incoming = pd.DataFrame([_news_item_to_row(item) for item in items], columns=NEWS_COLUMNS)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = pd.read_parquet(path)
        missing_columns = set(NEWS_COLUMNS) - {"title_hash"} - set(existing.columns)
        if missing_columns:
            raise ValueError(
                f"Stored news is missing columns: {', '.join(sorted(missing_columns))}"
            )
        if "title_hash" not in existing.columns:
            existing["title_hash"] = existing["title"].map(normalize_news_title_hash)
        incoming = pd.concat([existing.loc[:, NEWS_COLUMNS], incoming], ignore_index=True)

    incoming["published_at"] = pd.to_datetime(incoming["published_at"], utc=True, errors="raise")
    incoming["fetched_at"] = pd.to_datetime(incoming["fetched_at"], utc=True, errors="raise")
    incoming = incoming.sort_values(["fetched_at", "uuid"], kind="mergesort")
    by_url = incoming.drop_duplicates(subset=["normalized_url"], keep="last")
    titled = by_url[by_url["title_hash"].notna()].drop_duplicates(
        subset=["title_hash"],
        keep="last",
    )
    untitled = by_url[by_url["title_hash"].isna()]
    stored = (
        pd.concat([titled, untitled], ignore_index=True)
        .sort_values(["published_at", "uuid"])
        .reset_index(drop=True)
    )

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
    row["title_hash"] = normalize_news_title_hash(item.title)
    return row
