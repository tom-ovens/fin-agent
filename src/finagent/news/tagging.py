"""Pure company, sector, and theme enrichment for news metadata."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol

import yaml
from pydantic import BaseModel, ConfigDict, Field

from finagent.news.base import NewsItem, NewsTags
from finagent.universe import Stock

DEFAULT_THEMES_PATH = Path(__file__).resolve().parents[3] / "config" / "themes.yaml"


class NewsTagger(Protocol):
    """Interface for pluggable news classification implementations."""

    def tag(self, title: str, summary: str | None = None) -> NewsTags:
        """Return structured enrichment tags for a title and summary."""


class ThemeDefinition(BaseModel):
    """Bilingual keywords and optional exclusions for one theme."""

    model_config = ConfigDict(extra="forbid")

    fr: list[str] = Field(default_factory=list)
    en: list[str] = Field(default_factory=list)
    exclude_patterns: list[str] = Field(default_factory=list)


class EntityTagger:
    """Match configured company aliases, sectors, and bilingual themes."""

    def __init__(
        self,
        stocks: Sequence[Stock],
        themes_path: Path = DEFAULT_THEMES_PATH,
    ) -> None:
        self._stocks = list(stocks)
        self._aliases: dict[str, list[re.Pattern[str]]] = {}
        self._exclusions: dict[str, list[re.Pattern[str]]] = {}
        for stock in self._stocks:
            aliases = dict.fromkeys([stock.name, *stock.aliases])
            self._aliases[stock.ticker] = [
                _word_pattern(alias) for alias in aliases if _normalize_text(alias)
            ]
            self._exclusions[stock.ticker] = _compile_patterns(
                stock.exclude_patterns,
                f"exclude_patterns for {stock.ticker}",
            )

        self._themes = load_themes(themes_path)
        self._theme_keywords: dict[str, list[re.Pattern[str]]] = {}
        self._theme_exclusions: dict[str, list[re.Pattern[str]]] = {}
        for name, definition in self._themes.items():
            keywords = [*definition.fr, *definition.en]
            self._theme_keywords[name] = [
                _word_pattern(keyword) for keyword in keywords if _normalize_text(keyword)
            ]
            self._theme_exclusions[name] = _compile_patterns(
                definition.exclude_patterns,
                f"exclude_patterns for theme {name}",
            )

    def tag(self, title: str, summary: str | None = None) -> NewsTags:
        """Return tags whose whole-word patterns match title or summary text."""
        text = _normalize_text(" ".join(part for part in (title, summary or "") if part))
        tickers: list[str] = []
        sectors: list[str] = []
        for stock in self._stocks:
            if _has_non_excluded_match(
                self._aliases[stock.ticker],
                self._exclusions[stock.ticker],
                text,
            ):
                tickers.append(stock.ticker)
                if stock.sector not in sectors:
                    sectors.append(stock.sector)

        themes = [
            name
            for name in self._themes
            if _has_non_excluded_match(
                self._theme_keywords[name],
                self._theme_exclusions[name],
                text,
            )
        ]
        return NewsTags(tickers=tickers, sectors=sectors, themes=themes)


def enrich_news_item(item: NewsItem, tagger: NewsTagger) -> NewsItem:
    """Enrich an item while preserving tags assigned by its source."""
    tags = tagger.tag(item.title, item.description)
    update = {
        field: list(dict.fromkeys([*getattr(tags, field), *getattr(item, field)]))
        for field in ("tickers", "sectors", "themes")
    }
    return item.model_copy(update=update)


def load_themes(path: Path = DEFAULT_THEMES_PATH) -> dict[str, ThemeDefinition]:
    """Load and validate theme definitions from YAML."""
    if not path.is_file():
        raise FileNotFoundError(f"Theme configuration not found: {path}")
    with path.open(encoding="utf-8") as yaml_file:
        payload = yaml.safe_load(yaml_file)
    if not isinstance(payload, Mapping) or not isinstance(payload.get("themes"), Mapping):
        raise TypeError("Theme configuration must contain a themes mapping")
    if not payload["themes"]:
        raise ValueError("Theme configuration must define at least one theme")
    return {
        str(name): ThemeDefinition.model_validate(definition)
        for name, definition in payload["themes"].items()
    }


def _compile_patterns(patterns: Sequence[str], label: str) -> list[re.Pattern[str]]:
    try:
        return [re.compile(_normalize_text(pattern)) for pattern in patterns]
    except re.error as exc:
        raise ValueError(f"Invalid {label}: {exc}") from exc


def _word_pattern(value: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(_normalize_text(value))}(?!\w)")


def _has_non_excluded_match(
    keywords: Sequence[re.Pattern[str]],
    exclusions: Sequence[re.Pattern[str]],
    text: str,
) -> bool:
    for keyword in keywords:
        for match in keyword.finditer(text):
            context_start = max(0, match.start() - 80)
            context_end = min(len(text), match.end() + 80)
            excluded = any(
                exclusion.start() <= match.end() and exclusion.end() >= match.start()
                for pattern in exclusions
                for exclusion in pattern.finditer(text, context_start, context_end)
            )
            if not excluded:
                return True
    return False


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value).casefold()
    unaccented = "".join(char for char in decomposed if not unicodedata.combining(char))
    return unaccented.replace("’", "'").replace("‘", "'")
