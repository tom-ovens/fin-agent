"""Deterministic query routing for filing and news retrieval."""

import re
import unicodedata


def normalize_text(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    return re.sub(r"[^a-z0-9]+", " ", ascii_text).strip()


def normalize_reporting_period(value: str | None) -> str | None:
    if not value:
        return None
    normalized = normalize_text(value)
    annual = re.search(r"\bfy\s*(20\d{2})\b|\bannual(?:\s+report)?\s*(20\d{2})\b", normalized)
    if annual:
        year = annual.group(1) or annual.group(2)
        return f"FY{year}"
    year_match = re.search(r"\b(20\d{2})\b", normalized)
    if not year_match:
        return None
    year = year_match.group(1)
    if re.search(r"\b(?:h1|s1|first semester|premier semestre)\b", normalized):
        return f"H1 {year}"
    if re.search(r"\b(?:h2|s2|second semester|deuxieme semestre)\b", normalized):
        return f"H2 {year}"
    quarter_match = re.search(r"\b(?:q|t)\s*([1-4])\b|\b([1-4])\b", normalized)
    if quarter_match:
        quarter = quarter_match.group(1) or quarter_match.group(2)
        return f"Q{quarter} {year}"
    word_quarters = (
        ("first|premier|1er|1re", 1),
        ("second|deuxieme|2eme", 2),
        ("third|troisieme|3eme", 3),
        ("fourth|quatrieme|4eme", 4),
    )
    for words, quarter in word_quarters:
        if re.search(rf"\b(?:{words})\b.*\b(?:quarter|trimestre)\b", normalized):
            return f"Q{quarter} {year}"
    if re.search(r"\b(?:h1|half year|half-year|first half|premier semestre)\b", normalized):
        return f"H1 {year}"
    if re.search(r"\b(?:h2|second half|deuxieme semestre)\b", normalized):
        return f"H2 {year}"
    return (
        f"FY{year}"
        if re.search(r"\b(?:annual|annuel|annuelle|year|annee|fy)\b", normalized)
        else None
    )


def parse_reporting_period(text: str) -> str | None:
    normalized = normalize_text(text)
    year_matches = re.findall(r"\b20\d{2}\b", normalized)
    if not year_matches:
        return None
    year = year_matches[-1]
    if re.search(r"\b(?:h1|s1|first semester|premier semestre|first half)\b", normalized):
        return f"H1 {year}"
    if re.search(r"\b(?:h2|s2|second semester|deuxieme semestre|second half)\b", normalized):
        return f"H2 {year}"
    quarter_match = re.search(r"\b(?:q|t)\s*([1-4])\b", normalized)
    if quarter_match:
        return f"Q{quarter_match.group(1)} {year}"
    word_quarters = (
        ("first|premier|1er|1re", 1),
        ("second|deuxieme|2eme", 2),
        ("third|troisieme|3eme", 3),
        ("fourth|quatrieme|4eme", 4),
    )
    for words, quarter in word_quarters:
        if re.search(rf"\b(?:{words})\b.*\b(?:quarter|trimestre)\b", normalized):
            return f"Q{quarter} {year}"
    if re.search(r"\b(?:annual|annuel|annuelle|year|annee|fy)\b", normalized):
        return f"FY{year}"
    return None


METRIC_TERMS = {
    "revenue": ("revenue", "sales", "chiffre", "affaires", "ca"),
    "profit": ("profit", "net income", "resultat net", "benefice net"),
    "ebitda": ("ebitda", "operating result", "resultat operationnel"),
    "debt": ("debt", "net debt", "dette nette", "endettement"),
    "guidance": ("guidance", "outlook", "perspectives", "prevision"),
    "dividend": ("dividend", "distribution", "coupon"),
    "capex": ("capex", "capital expenditure", "investissement", "immobilisations"),
    "growth": ("growth", "croissance", "progression", "hausse"),
    "margin": ("margin", "marge"),
}


def expand_metric_query(question: str) -> str:
    normalized = normalize_text(question)
    terms: list[str] = []
    for metric_terms in METRIC_TERMS.values():
        if any(normalize_text(term) in normalized for term in metric_terms):
            terms.extend(metric_terms)
    return " ".join(dict.fromkeys([question, *terms]))
