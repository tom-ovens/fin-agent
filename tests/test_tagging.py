import pytest

from finagent.news.tagging import EntityTagger
from finagent.universe import Stock


def stock(
    ticker: str,
    name: str,
    aliases: list[str] | None = None,
    exclude_patterns: list[str] | None = None,
    sector: str = "Sector",
) -> Stock:
    return Stock(
        ticker=ticker,
        name=name,
        isin=f"ISIN-{ticker}",
        sector=sector,
        aliases=aliases or [],
        exclude_patterns=exclude_patterns or [],
    )


def test_entity_tagger_matches_case_insensitive_whole_aliases_and_exclusions():
    tagger = EntityTagger(
        [
            stock("AI.PA", "Air Liquide"),
            stock(
                "TTE.PA",
                "TotalEnergies",
                aliases=["Total"],
                exclude_patterns=[r"\btotal\s+(?:de|des|du|la|les)\b"],
            ),
            stock(
                "AC.PA",
                "Accor",
                exclude_patterns=[r"\baccor\s+\d{2}[a-z0-9]+"],
            ),
        ]
    )

    assert tagger.tag("AIR LIQUIDE signe un accord").tickers == ["AI.PA"]
    assert tagger.tag("air pollution worsens").tickers == []
    assert tagger.tag("Le total des ventes progresse").tickers == []
    assert tagger.tag("TotalEnergies annonce un investissement").tickers == ["TTE.PA"]
    assert tagger.tag("Le total des ventes, puis Total annonce ses résultats").tickers == ["TTE.PA"]
    assert tagger.tag("ACCOR 22SPLOPENC").tickers == []
    assert tagger.tag("ACCOR présente ses résultats").tickers == ["AC.PA"]


def test_entity_tagger_derives_sectors_and_matches_accent_insensitive_themes():
    tagger = EntityTagger(
        [
            stock("TTE.PA", "TotalEnergies", aliases=["Total"], sector="Energy"),
            stock("AI.PA", "Air Liquide", sector="Industrials"),
        ]
    )

    tags = tagger.tag(
        "TotalEnergies annonce des résultats trimestriels après la hausse du pétrole."
    )
    assert tags.tickers == ["TTE.PA"]
    assert tags.sectors == ["Energy"]
    assert tags.themes == ["oil_energy", "earnings"]


def test_entity_tagger_theme_keywords_use_word_boundaries():
    tagger = EntityTagger([stock("ONE.PA", "One")])

    assert "commodities_other" not in tagger.tag("Goldman Sachs publie une note.").themes
    assert "inflation" not in tagger.tag("The inflatable market grew.").themes


def test_entity_tagger_rejects_invalid_exclusion_regex():
    with pytest.raises(ValueError, match="Invalid exclude_patterns"):
        EntityTagger(
            [
                stock(
                    "TTE.PA",
                    "TotalEnergies",
                    exclude_patterns=["["],
                )
            ]
        )
