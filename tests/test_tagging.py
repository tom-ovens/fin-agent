import pytest

from finagent.news.tagging import EntityTagger
from finagent.universe import Stock


def stock(
    ticker: str,
    name: str,
    aliases: list[str] | None = None,
    exclude_patterns: list[str] | None = None,
) -> Stock:
    return Stock(
        ticker=ticker,
        name=name,
        isin=f"ISIN-{ticker}",
        sector="Sector",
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

    assert tagger.tag("AIR LIQUIDE signe un accord") == ["AI.PA"]
    assert tagger.tag("air pollution worsens") == []
    assert tagger.tag("Le total des ventes progresse") == []
    assert tagger.tag("TotalEnergies annonce un investissement") == ["TTE.PA"]
    assert tagger.tag("Le total des ventes, puis Total annonce ses résultats") == ["TTE.PA"]
    assert tagger.tag("ACCOR 22SPLOPENC") == []
    assert tagger.tag("ACCOR présente ses résultats") == ["AC.PA"]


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
