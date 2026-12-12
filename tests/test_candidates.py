from datetime import UTC, date, datetime

import pandas as pd

from finagent.exposures import Exposure
from finagent.moves import MarketMove
from finagent.news.candidates import (
    NewsWindow,
    candidate_news,
    news_window_for_move,
)


def test_candidate_news_filters_window_and_ranks_direct_sector_theme_then_recency():
    move = MarketMove(
        asset="TTE.PA",
        asset_type="stock",
        date=date(2025, 1, 6),
        close=50,
        previous_close=49,
        change=2,
        change_unit="percent",
    )
    window = NewsWindow(
        start=datetime(2025, 1, 3, 16, 30, tzinfo=UTC),
        end=datetime(2025, 1, 6, 16, 30, tzinfo=UTC),
    )
    news = pd.DataFrame(
        [
            {
                "title": "Older direct article",
                "url": "https://example.com/direct-old",
                "source": "feed",
                "published_at": "2025-01-04T10:00:00Z",
                "tickers": ["TTE.PA"],
                "sectors": [],
                "themes": [],
            },
            {
                "title": "Newest direct article",
                "url": "https://example.com/direct-new",
                "source": "feed",
                "published_at": "2025-01-06T16:00:00Z",
                "tickers": ["TTE.PA"],
                "sectors": [],
                "themes": [],
            },
            {
                "title": "Recent sector article",
                "url": "https://example.com/sector",
                "source": "feed",
                "published_at": "2025-01-06T15:00:00Z",
                "tickers": [],
                "sectors": ["Energy"],
                "themes": [],
            },
            {
                "title": "Most recent theme article",
                "url": "https://example.com/theme",
                "source": "feed",
                "published_at": "2025-01-06T16:15:00Z",
                "tickers": [],
                "sectors": [],
                "themes": ["oil_energy"],
            },
            {
                "title": "At previous close",
                "url": "https://example.com/before",
                "source": "feed",
                "published_at": "2025-01-03T16:30:00Z",
                "tickers": ["TTE.PA"],
                "sectors": [],
                "themes": [],
            },
            {
                "title": "After current close",
                "url": "https://example.com/after",
                "source": "feed",
                "published_at": "2025-01-06T16:31:00Z",
                "tickers": ["TTE.PA"],
                "sectors": [],
                "themes": [],
            },
        ]
    )
    exposures = [
        Exposure(
            theme="oil_energy",
            ticker_or_sector="Energy",
            direction="mixed",
            note="Approximate",
        )
    ]

    candidates = candidate_news(move, window, news, exposures, sector="Energy")

    assert [candidate.title for candidate in candidates] == [
        "Newest direct article",
        "Older direct article",
        "Recent sector article",
        "Most recent theme article",
    ]
    assert [candidate.match_type for candidate in candidates] == [
        "ticker",
        "ticker",
        "sector",
        "theme",
    ]
    assert "oil_energy -> Energy" in candidates[-1].why


def test_news_window_uses_previous_available_trading_date_and_paris_close():
    prices = pd.DataFrame(
        {
            "ticker": ["TTE.PA", "TTE.PA"],
            "date": [date(2025, 1, 3), date(2025, 1, 6)],
            "close": [49.0, 50.0],
        }
    )

    window = news_window_for_move(prices, "TTE.PA", date(2025, 1, 6))

    assert window.start == datetime(2025, 1, 3, 16, 30, tzinfo=UTC)
    assert window.end == datetime(2025, 1, 6, 16, 30, tzinfo=UTC)
