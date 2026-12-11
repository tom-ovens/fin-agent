from datetime import date

import pandas as pd
import pytest

from finagent.market.yahoo import OUTPUT_COLUMNS, YahooFinanceProvider


def test_fetch_prices_normalizes_yahoo_multiindex_response(monkeypatch):
    index = pd.to_datetime(["2024-01-02", "2024-01-03"])
    columns = pd.MultiIndex.from_product(
        [["TICKER.PA"], ["Open", "High", "Low", "Close", "Volume"]]
    )
    downloaded = pd.DataFrame(
        [[10, 12, 9, 11, 100], [11, 13, 10, 12, 120]],
        index=index,
        columns=columns,
    )
    monkeypatch.setattr("finagent.market.yahoo.yf.download", lambda **kwargs: downloaded)

    result = YahooFinanceProvider().fetch_prices(["TICKER.PA"], date(2024, 1, 1))

    assert tuple(result.columns) == OUTPUT_COLUMNS
    assert result["ticker"].tolist() == ["TICKER.PA", "TICKER.PA"]
    assert result["close"].tolist() == [11, 12]


def test_fetch_prices_retries_download_failure(monkeypatch):
    index = pd.to_datetime(["2024-01-02"])
    downloaded = pd.DataFrame(
        [[10, 12, 9, 11, 100]],
        index=index,
        columns=["Open", "High", "Low", "Close", "Volume"],
    )
    responses = iter([RuntimeError("temporary network failure"), downloaded])
    calls = []

    def fake_download(**kwargs):
        calls.append(kwargs)
        response = next(responses)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr("finagent.market.yahoo.yf.download", fake_download)
    monkeypatch.setattr("finagent.market.yahoo.time.sleep", lambda delay: None)

    result = YahooFinanceProvider().fetch_prices(["TICKER.PA"], date(2024, 1, 1))

    assert len(calls) == 2
    assert result.iloc[0]["close"] == 11


def test_fetch_prices_rejects_unexpected_provider_schema(monkeypatch):
    downloaded = pd.DataFrame(
        {"Unexpected": [1]},
        index=pd.to_datetime(["2024-01-02"]),
    )
    monkeypatch.setattr("finagent.market.yahoo.yf.download", lambda **kwargs: downloaded)

    with pytest.raises(ValueError, match="missing columns"):
        YahooFinanceProvider().fetch_prices(["TICKER.PA"], date(2024, 1, 1))
