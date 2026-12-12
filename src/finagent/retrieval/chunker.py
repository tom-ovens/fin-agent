"""Passage chunking for retrieval sources."""

import re
import unicodedata

CHUNKER_VERSION = "passage-v1"
TARGET_CHARACTERS = 1_600
OVERLAP_CHARACTERS = 200

_BOILERPLATE_RE = re.compile(
    r"\b(?:avertissement|risk factors?|forward[- ]looking statements?|"
    r"mise en garde|limites de responsabilit[eé])\b",
    re.IGNORECASE,
)


def detect_language(text: str) -> str:
    """Use the existing lightweight French/English heuristic."""

    if not text.strip():
        return "unknown"
    normalized = unicodedata.normalize("NFKD", text.casefold())
    ascii_text = "".join(char for char in normalized if not unicodedata.combining(char))
    words = re.findall(r"[a-z]+", ascii_text)
    if not words:
        return "unknown"
    counts = {
        "fr": sum(word in _FRENCH_WORDS for word in words),
        "en": sum(word in _ENGLISH_WORDS for word in words),
    }
    selected = max(counts, key=counts.get)
    if counts[selected] == 0:
        return "unknown"
    if abs(counts["fr"] - counts["en"]) <= max(2, len(words) // 100):
        return "uncertain"
    return selected


def is_low_text(text: str) -> bool:
    return sum(not char.isspace() for char in text) < 40


def is_boilerplate_candidate(text: str) -> bool:
    return bool(_BOILERPLATE_RE.search(text))


def chunk_text(
    text: str,
    *,
    target_characters: int = TARGET_CHARACTERS,
    overlap_characters: int = OVERLAP_CHARACTERS,
) -> list[str]:
    """Split text near headings, paragraphs and words with bounded overlap."""

    if target_characters < 1:
        raise ValueError("target_characters must be positive")
    if overlap_characters < 0:
        raise ValueError("overlap_characters cannot be negative")
    if overlap_characters >= target_characters:
        raise ValueError("overlap_characters must be smaller than target_characters")

    normalized = text.strip()
    if not normalized:
        return []

    segments: list[str] = []
    for block in re.split(r"\n\s*\n", normalized):
        block = block.strip()
        if not block:
            continue
        if len(block) <= target_characters:
            segments.append(block)
            continue
        for sentence in re.split(r"(?<=[.!?])\s+|\n", block):
            sentence = sentence.strip()
            if not sentence:
                continue
            if len(sentence) <= target_characters:
                segments.append(sentence)
                continue
            start = 0
            while start < len(sentence):
                end = min(start + target_characters, len(sentence))
                cut = sentence.rfind(" ", start, end + 1)
                if cut <= start:
                    cut = end
                piece = sentence[start:cut].strip()
                if piece:
                    segments.append(piece)
                start = cut

    passages: list[str] = []
    current = ""
    for segment in segments:
        candidate = f"{current}\n{segment}" if current else segment
        if len(candidate) <= target_characters:
            current = candidate
            continue
        if current:
            passages.append(current)
        overlap = current[-overlap_characters:].strip() if overlap_characters and current else ""
        combined = f"{overlap}\n{segment}".strip() if overlap else segment
        current = combined[:target_characters].strip()
    if current:
        passages.append(current)
    return passages


_FRENCH_WORDS = {
    "accord",
    "activite",
    "annee",
    "augmentation",
    "ca",
    "chiffre",
    "commerce",
    "croissance",
    "dans",
    "groupe",
    "milliards",
    "millions",
    "rapport",
    "resultat",
    "resultats",
    "revenu",
    "semestre",
}

_ENGLISH_WORDS = {
    "activity",
    "growth",
    "million",
    "operating",
    "reported",
    "revenue",
    "sales",
    "share",
    "year",
}
