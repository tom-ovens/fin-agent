"""Match configured company aliases in news metadata."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from finagent.universe import Stock


class EntityTagger:
    """Tag news text with matching universe tickers."""

    def __init__(self, stocks: Sequence[Stock]) -> None:
        self._stocks = list(stocks)
        self._aliases: dict[str, list[re.Pattern[str]]] = {}
        self._exclusions: dict[str, list[re.Pattern[str]]] = {}
        for stock in self._stocks:
            aliases = dict.fromkeys([stock.name, *stock.aliases])
            self._aliases[stock.ticker] = [
                re.compile(rf"(?<!\w){re.escape(_normalize_text(alias))}(?!\w)")
                for alias in aliases
                if _normalize_text(alias)
            ]
            try:
                self._exclusions[stock.ticker] = [
                    re.compile(pattern, re.IGNORECASE) for pattern in stock.exclude_patterns
                ]
            except re.error as exc:
                raise ValueError(f"Invalid exclude_patterns for {stock.ticker}: {exc}") from exc

    def tag(self, title: str, summary: str | None = None) -> list[str]:
        """Return tickers whose aliases match title or summary text."""
        text = _normalize_text(" ".join(part for part in (title, summary or "") if part))
        matches: list[str] = []
        for stock in self._stocks:
            matched = False
            for alias_pattern in self._aliases[stock.ticker]:
                for match in alias_pattern.finditer(text):
                    context_start = max(0, match.start() - 80)
                    context_end = min(len(text), match.end() + 80)
                    excluded = any(
                        exclusion_match.start() <= match.end()
                        and exclusion_match.end() >= match.start()
                        for pattern in self._exclusions[stock.ticker]
                        for exclusion_match in pattern.finditer(text, context_start, context_end)
                    )
                    if excluded:
                        continue
                    matches.append(stock.ticker)
                    matched = True
                    break
                if matched:
                    break
        return matches


def _normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return normalized.replace("’", "'").replace("‘", "'")
