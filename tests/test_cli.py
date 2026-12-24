import json
from datetime import date
from types import SimpleNamespace

import pandas as pd
import pymupdf
from typer.testing import CliRunner

from finagent import cli
from finagent.news.base import MarketauxEntity
from finagent.news.rss import FeedCheckReport
from finagent.validation import ValidationReport

runner = CliRunner()


def test_evaluate_gold_cli_prints_cached_metrics(monkeypatch):
    monkeypatch.setattr(
        cli,
        "run_gold_evaluation",
        lambda root, limit, include_dense, frozen=True, split="all": {
            "variants": {
                "bm25": {
                    "n": 26,
                    "hit1": 0.500,
                    "recall5": 0.650,
                    "recall10": 0.700,
                    "mrr": 0.550,
                    "ndcg10": 0.600,
                    "filter_violations": 0,
                },
            },
        },
    )

    result = runner.invoke(cli.app, ["evaluate-gold", "--limit", "5", "--include-dense"])

    assert result.exit_code == 0
    assert "Gold-only retrieval evaluation" in result.output
    assert "bm25" in result.output
    assert "0.500" in result.output


def test_inspect_pdf_page_cli_outputs_table_data_and_reports_missing_file(monkeypatch, tmp_path):
    from finagent.filings.pdf import ExtractedPdfPage, ExtractedPdfTable, PdfPageInspection

    sample = PdfPageInspection(
        page=ExtractedPdfPage(
            page_number=2,
            page_label=None,
            text="Revenue",
            extractor_version="fixture",
            extraction_status="ok",
        ),
        tables=[
            ExtractedPdfTable(
                bbox=(0, 0, 1, 1),
                header=["Metric", "2025"],
                external_header=False,
                rows=[["Revenue", "100"]],
            )
        ],
    )
    monkeypatch.setattr(cli, "inspect_pdf_page", lambda path, page: sample)
    result = runner.invoke(cli.app, ["inspect-pdf-page", "report.pdf", "--page", "2"])
    assert result.exit_code == 0
    assert json.loads(result.output)["tables"][0]["rows"] == [["Revenue", "100"]]

    def missing(path, page):
        raise FileNotFoundError("missing")

    monkeypatch.setattr(cli, "inspect_pdf_page", missing)
    failed = runner.invoke(
        cli.app, ["inspect-pdf-page", str(tmp_path / "missing.pdf"), "--page", "1"]
    )
    assert failed.exit_code != 0
    assert "PDF inspection failed: missing" in failed.output


def test_inspect_pdf_page_cli_json_with_real_pdf(tmp_path):
    pdf = tmp_path / "report.pdf"
    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((72, 72), "Fixture report")
        document.save(pdf)
    result = runner.invoke(cli.app, ["inspect-pdf-page", str(pdf), "--page", "1"])
    assert result.exit_code == 0
    assert json.loads(result.stdout)["page"]["text"] == "Fixture report"


def test_ingest_prices_command_uses_provider_and_stores_rows(monkeypatch):
    provider_calls = []
    stored = []
    prices = pd.DataFrame({"ticker": ["ONE.PA"]})

    class FakeProvider:
        def fetch_prices(self, tickers, start):
            provider_calls.append((tickers, start))
            return prices

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA"), SimpleNamespace(ticker="TWO.PA")],
    )
    monkeypatch.setattr(cli, "YahooFinanceProvider", FakeProvider)
    monkeypatch.setattr(
        cli,
        "upsert_prices",
        lambda frame, path: stored.append((frame, path)) or 1,
    )

    result = runner.invoke(cli.app, ["ingest-prices", "--start", "2024-01-01"])

    assert result.exit_code == 0
    assert provider_calls == [(["ONE.PA", "TWO.PA"], date(2024, 1, 1))]
    assert stored[0][0] is prices
    assert "Stored 1 unique price rows" in result.output


def test_ingest_factors_uses_confirmed_symbols_and_separate_storage(monkeypatch, tmp_path):
    calls = []
    stored = []
    factor = SimpleNamespace(factor="cac40", symbol="^FCHI")
    provider_data = pd.DataFrame(
        {
            "ticker": ["^FCHI"],
            "date": [date(2025, 1, 2)],
            "open": [100.0],
            "high": [102.0],
            "low": [99.0],
            "close": [101.0],
            "volume": [0],
        }
    )

    class FakeProvider:
        def fetch_prices(self, tickers, start):
            calls.append((tickers, start))
            return provider_data

    monkeypatch.setattr(cli, "load_factors", lambda: [factor])
    monkeypatch.setattr(cli, "YahooFinanceProvider", FakeProvider)
    monkeypatch.setattr(cli, "FACTOR_PRICES_PATH", tmp_path / "factors.parquet")
    monkeypatch.setattr(
        cli,
        "upsert_factor_prices",
        lambda frame, path: stored.append((frame, path)) or 1,
    )

    result = runner.invoke(cli.app, ["ingest-factors", "--start", "2025-01-01"])

    assert result.exit_code == 0
    assert calls == [(["^FCHI"], date(2025, 1, 1))]
    assert stored[0][0]["factor"].tolist() == ["cac40"]
    assert "ticker" not in stored[0][0].columns
    assert stored[0][1] == tmp_path / "factors.parquet"
    assert "Stored 1 unique factor rows" in result.output


def test_detect_moves_command_prints_stock_and_factor_moves(monkeypatch):
    prices = pd.DataFrame(
        {
            "ticker": ["AIR.PA", "AIR.PA"],
            "date": [date(2025, 1, 2), date(2025, 1, 3)],
            "close": [100.0, 105.0],
        }
    )
    factors = pd.DataFrame(
        {
            "factor": ["vix", "vix"],
            "date": [date(2025, 1, 2), date(2025, 1, 3)],
            "close": [20.0, 22.0],
        }
    )
    monkeypatch.setattr(cli, "read_prices", lambda path: prices)
    monkeypatch.setattr(cli, "read_factor_prices", lambda path: factors)
    monkeypatch.setattr(
        cli,
        "load_factors",
        lambda: [
            SimpleNamespace(
                factor="vix",
                move_measure="percentage_return",
            )
        ],
    )

    result = runner.invoke(
        cli.app,
        ["detect-moves", "--date", "2025-01-03", "--z", "2.0"],
    )

    assert result.exit_code == 0
    assert "stock AIR.PA" in result.output
    assert "factor vix" in result.output
    assert "No trailing z-scores available yet" in result.output


def test_explain_candidates_command_shows_move_and_match_reason(monkeypatch):
    prices = pd.DataFrame(
        {
            "ticker": ["TTE.PA", "TTE.PA"],
            "date": [date(2025, 1, 2), date(2025, 1, 3)],
            "close": [50.0, 51.0],
        }
    )
    news = pd.DataFrame(
        [
            {
                "title": "TotalEnergies market update",
                "url": "https://example.com/article",
                "source": "feed",
                "published_at": "2025-01-03T10:00:00Z",
                "tickers": ["TTE.PA"],
                "sectors": ["Energy"],
                "themes": [],
            }
        ]
    )
    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="TTE.PA", sector="Energy")],
    )
    monkeypatch.setattr(cli, "read_prices", lambda path: prices)
    monkeypatch.setattr(cli, "read_news", lambda path: news)
    monkeypatch.setattr(cli, "load_exposures", lambda **kwargs: [])

    result = runner.invoke(
        cli.app,
        ["explain-candidates", "--date", "2025-01-03", "--ticker", "TTE.PA"],
    )

    assert result.exit_code == 0
    assert "stock TTE.PA" in result.output
    assert "TotalEnergies market update" in result.output
    assert "direct ticker match: TTE.PA" in result.output


def test_validate_command_reports_invalid_dataset(monkeypatch, tmp_path):
    report = ValidationReport(
        issues=[
            {
                "code": "missing_universe_tickers",
                "message": "No price rows found for tickers: ONE.PA",
                "severity": "error",
            }
        ]
    )
    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA")],
    )
    monkeypatch.setattr(cli, "read_prices", lambda path: pd.DataFrame())
    monkeypatch.setattr(cli, "validate_prices", lambda prices, tickers: report)
    monkeypatch.setattr(cli, "FILINGS_PATH", tmp_path / "filings.parquet")
    monkeypatch.setattr(cli, "FILING_CHUNKS_PATH", tmp_path / "filing_chunks.parquet")

    result = runner.invoke(cli.app, ["validate"])

    assert result.exit_code == 1
    assert "ERROR: No price rows found for tickers: ONE.PA" in result.output


def test_cli_reports_incomplete_official_universe_without_traceback(monkeypatch):
    def incomplete_universe():
        raise ValueError("Universe must contain exactly 40 stocks; found 3")

    monkeypatch.setattr(cli, "load_universe", incomplete_universe)

    result = runner.invoke(cli.app, ["validate"])

    assert result.exit_code == 2
    assert "Universe must contain exactly 40 stocks; found 3" in result.output
    assert "Traceback" not in result.output


def test_resolve_symbols_saves_exact_match_and_reports_unresolved(monkeypatch, tmp_path):
    universe = [
        SimpleNamespace(
            ticker="ONE.PA",
            name="Sample Company",
            aliases=["Sample Co"],
            isin="FR0000000001",
            marketaux_symbol=None,
        ),
        SimpleNamespace(
            ticker="TWO.PA",
            name="Unresolved Company",
            aliases=[],
            isin="FR0000000002",
            marketaux_symbol=None,
        ),
    ]
    updates = []

    class FakeProvider:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def search_entities(self, company_name):
            if company_name == "Sample Company":
                return [
                    MarketauxEntity(
                        symbol="ONE.PA",
                        name="Sample Company",
                        type="equity",
                        country="France",
                    )
                ]
            return [MarketauxEntity(symbol="NOT-EXACT", name="Different Company")]

    monkeypatch.setattr(cli, "load_universe", lambda: universe)
    monkeypatch.setattr(cli, "MarketauxProvider", FakeProvider)
    monkeypatch.setattr(cli, "SYMBOL_REVIEW_PATH", tmp_path / "symbol_review.csv")
    monkeypatch.setattr(
        cli,
        "update_marketaux_symbols",
        lambda path, values, clear: updates.append((path, values, clear)),
    )

    result = runner.invoke(cli.app, ["resolve-symbols"])

    assert result.exit_code == 0
    assert updates == [(cli.UNIVERSE_PATH, {"ONE.PA": "ONE.PA"}, set())]
    assert "Unresolved Company (TWO.PA)" in result.output


def test_resolve_symbols_writes_uncertain_candidates_to_review_csv(monkeypatch, tmp_path):
    stock = SimpleNamespace(
        ticker="ONE.PA",
        name="Sample Company",
        aliases=[],
        isin="FR0000000001",
        marketaux_symbol=None,
    )

    class FakeProvider:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def search_entities(self, company_name):
            return [
                MarketauxEntity(
                    symbol="OTHER.PA",
                    name="Sample Company",
                    type="equity",
                    country="France",
                )
            ]

    review_path = tmp_path / "symbol_review.csv"
    monkeypatch.setattr(cli, "load_universe", lambda: [stock])
    monkeypatch.setattr(cli, "MarketauxProvider", FakeProvider)
    monkeypatch.setattr(cli, "SYMBOL_REVIEW_PATH", review_path)
    monkeypatch.setattr(cli, "update_marketaux_symbols", lambda *args: None)

    result = runner.invoke(cli.app, ["resolve-symbols"])

    assert result.exit_code == 0
    assert "OTHER.PA" in review_path.read_text(encoding="utf-8")
    assert "Candidate symbol differs from the universe ticker" in review_path.read_text(
        encoding="utf-8"
    )


def test_match_marketaux_symbol_requires_french_equity_and_local_ticker_isin_match():
    stock = cli.Stock(
        ticker="AIR.PA",
        name="Airbus",
        isin="NL0000235190",
        sector="Industrials",
    )
    candidates = [
        MarketauxEntity(
            symbol="AIR.DU",
            name="Airbus",
            type="equity",
            country="Germany",
        ),
        MarketauxEntity(
            symbol="AIR.PA",
            name="Airbus SE",
            type="equity",
            country="France",
            isin="NL0000235190",
        ),
    ]

    assert cli._match_marketaux_symbol(stock, candidates) == "AIR.PA"


def test_match_marketaux_symbol_rejects_candidate_with_mismatched_isin():
    stock = cli.Stock(
        ticker="AIR.PA",
        name="Airbus",
        isin="NL0000235190",
        sector="Industrials",
    )

    assert (
        cli._match_marketaux_symbol(
            stock,
            [
                MarketauxEntity(
                    symbol="AIR.PA",
                    name="Airbus",
                    type="equity",
                    country="France",
                    isin="FR0000000000",
                )
            ],
        )
        is None
    )


def test_match_marketaux_symbol_prefers_exact_universe_ticker_when_candidates_are_ambiguous():
    stock = cli.Stock(
        ticker="ERF.PA",
        name="Eurofins Scientific",
        isin="FR0014000MR3",
        sector="Health Care",
    )
    candidates = [
        MarketauxEntity(
            symbol="ERFNV.PA",
            name="Eurofins Scientific SE",
            type="equity",
            country="France",
        ),
        MarketauxEntity(
            symbol="ERF.PA",
            name="Eurofins Scientific SE",
            type="equity",
            country="France",
            isin="FR0014000MR3",
        ),
    ]

    assert cli._match_marketaux_symbol(stock, candidates) == "ERF.PA"


def test_match_marketaux_symbol_does_not_match_company_name_inside_product_name():
    stock = cli.Stock(
        ticker="AC.PA",
        name="Accor",
        isin="FR0000120404",
        sector="Consumer Discretionary",
    )
    candidates = [
        MarketauxEntity(
            symbol="92SKC.PA",
            name="ACCOR 22SPLOPENC",
            type="equity",
            country="France",
        ),
        MarketauxEntity(
            symbol="61EVC.PA",
            name="ACCOR 28TCIOPENC",
            type="equity",
            country="France",
        ),
    ]

    assert cli._match_marketaux_symbol(stock, candidates) is None


def test_ingest_news_marketaux_does_not_filter_by_resolved_symbols(monkeypatch, tmp_path):
    calls = []
    stored = []

    class FakeProvider:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def fetch_news(self, query):
            calls.append(query)
            return SimpleNamespace(items=[], stopped_reason=None, quota_remaining=98)

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [
            SimpleNamespace(
                ticker="ONE.PA",
                name="One",
                marketaux_symbol="EXACT.ONE.PA",
            ),
            SimpleNamespace(
                ticker="TWO.PA",
                name="Two",
                marketaux_symbol="EXACT.TWO.PA",
            ),
        ],
    )
    monkeypatch.setattr(cli, "MarketauxProvider", FakeProvider)
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(
        cli,
        "upsert_news",
        lambda items, path: stored.append((items, path)) or 2,
    )

    result = runner.invoke(
        cli.app,
        ["ingest-news", "--provider", "marketaux", "--since", "2025-01-01"],
    )

    assert result.exit_code == 0
    assert len(calls) == 1
    assert calls[0].symbols == []
    assert calls[0].published_after == date(2025, 1, 1)
    assert calls[0].language == "en"
    assert calls[0].limit == 25
    assert stored == [([], tmp_path / "news.parquet")]
    assert "news.parquet now contains 2 unique news items" in result.output


def test_ingest_news_defaults_to_rss(monkeypatch, tmp_path):
    calls = []

    class FakeProvider:
        def __init__(self, stocks, **kwargs):
            calls.append((stocks, kwargs))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def fetch_news(self, query):
            calls.append(query)
            return SimpleNamespace(
                items=[],
                stopped_reason=None,
                quota_remaining=None,
                skipped_feeds=[],
            )

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA", marketaux_symbol=None)],
    )
    monkeypatch.setattr(cli, "RssProvider", FakeProvider)
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(cli, "upsert_news", lambda items, path: 0)

    result = runner.invoke(cli.app, ["ingest-news", "--since", "2025-01-01"])

    assert result.exit_code == 0
    assert calls[0][0][0].ticker == "ONE.PA"
    assert calls[0][1]["feed_names"] is None
    assert calls[1].symbols == ["ONE.PA"]
    assert calls[1].published_after == date(2025, 1, 1)
    assert "news.parquet now contains 0 unique news items" in result.output


def test_ingest_news_selects_named_rss_feeds(monkeypatch, tmp_path):
    provider_args = []

    class FakeProvider:
        def __init__(self, stocks, **kwargs):
            provider_args.append((stocks, kwargs))

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def fetch_news(self, query):
            return SimpleNamespace(
                items=[],
                stopped_reason=None,
                quota_remaining=None,
                skipped_feeds=[],
            )

    monkeypatch.setattr(cli, "load_universe", lambda: [SimpleNamespace(ticker="ONE.PA")])
    monkeypatch.setattr(cli, "RssProvider", FakeProvider)
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(cli, "upsert_news", lambda items, path: 0)

    result = runner.invoke(
        cli.app,
        [
            "ingest-news",
            "--since",
            "2025-01-01",
            "--feeds",
            "amf_news,easybourse_articles",
            "--max-google-companies",
            "3",
        ],
    )

    assert result.exit_code == 0
    assert provider_args[0][1]["feed_names"] == ["amf_news", "easybourse_articles"]
    assert provider_args[0][1]["max_google_companies"] == 3


def test_feeds_check_prints_verification_fields_and_samples(monkeypatch):
    class FakeProvider:
        def __init__(self, stocks, **kwargs):
            self.kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def check_feeds(self, stale_after_days=7):
            return [
                FeedCheckReport(
                    feed_name="amf_news",
                    url="https://amf.example/rss",
                    robots_status=200,
                    robots_allowed=True,
                    http_status=200,
                    entry_count=1,
                    fields_present={"title": 1, "link": 1, "source": 0},
                    sample_titles=["AMF publie un guide"],
                )
            ]

    monkeypatch.setattr(cli, "load_universe", lambda: [SimpleNamespace(ticker="ONE.PA")])
    monkeypatch.setattr(cli, "RssProvider", FakeProvider)

    result = runner.invoke(cli.app, ["feeds-check"])

    assert result.exit_code == 0
    assert "Robots: HTTP 200, allowed" in result.output
    assert "title=1, link=1, source=0" in result.output
    assert "AMF publie un guide" in result.output


def test_feeds_check_supports_json_and_fails_for_unhealthy_enabled_feeds(monkeypatch):
    observed_thresholds = []

    class FakeProvider:
        def __init__(self, stocks, **kwargs):
            self.kwargs = kwargs

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def check_feeds(self, stale_after_days=7):
            observed_thresholds.append(stale_after_days)
            return [
                FeedCheckReport(
                    feed_name="amf_news",
                    url="https://amf.example/rss",
                    status="EMPTY",
                    enabled=True,
                )
            ]

    monkeypatch.setattr(cli, "load_universe", lambda: [SimpleNamespace(ticker="ONE.PA")])
    monkeypatch.setattr(cli, "RssProvider", FakeProvider)

    result = runner.invoke(
        cli.app,
        ["feeds-check", "--feeds", "amf_news", "--stale-days", "3", "--json"],
    )

    assert result.exit_code == 1
    assert '"status": "EMPTY"' in result.output
    assert observed_thresholds == [3]


def test_feeds_check_ignores_disabled_feeds_for_exit_code(monkeypatch):
    class FakeProvider:
        def __init__(self, stocks, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def check_feeds(self, stale_after_days=7):
            return [
                FeedCheckReport(
                    feed_name="google_news_company",
                    url="https://news.google.com/rss",
                    enabled=False,
                    status="DISABLED",
                )
            ]

    monkeypatch.setattr(cli, "load_universe", lambda: [SimpleNamespace(ticker="ONE.PA")])
    monkeypatch.setattr(cli, "RssProvider", FakeProvider)

    result = runner.invoke(cli.app, ["feeds-check"])

    assert result.exit_code == 0
    assert '"status":' not in result.output
    assert "status=DISABLED" in result.output


def test_ingest_news_all_skips_marketaux_without_key(monkeypatch, tmp_path):
    class FakeRssProvider:
        def __init__(self, stocks, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def fetch_news(self, query):
            return SimpleNamespace(
                items=[],
                stopped_reason=None,
                quota_remaining=None,
                skipped_feeds=[],
            )

    class MissingKeyProvider:
        def __init__(self):
            raise ValueError("Set MARKETAUX_API_KEY in the environment before using Marketaux")

    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA", marketaux_symbol="ONE.PA")],
    )
    monkeypatch.setattr(cli, "RssProvider", FakeRssProvider)
    monkeypatch.setattr(cli, "MarketauxProvider", MissingKeyProvider)
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(cli, "upsert_news", lambda items, path: 0)

    result = runner.invoke(
        cli.app,
        ["ingest-news", "--provider", "all", "--since", "2025-01-01"],
    )

    assert result.exit_code == 0
    assert "Marketaux was skipped" in result.output


def test_validate_command_runs_news_checks_when_news_file_exists(monkeypatch, tmp_path):
    invalid_news = ValidationReport(
        issues=[
            {
                "code": "empty_news_title",
                "message": "Found 1 news items with an empty title",
                "severity": "error",
            }
        ]
    )
    news_path = tmp_path / "news.parquet"
    news_path.touch()
    monkeypatch.setattr(
        cli,
        "load_universe",
        lambda: [SimpleNamespace(ticker="ONE.PA")],
    )
    monkeypatch.setattr(cli, "read_prices", lambda path: pd.DataFrame())
    monkeypatch.setattr(
        cli,
        "validate_prices",
        lambda prices, tickers: ValidationReport(issues=[]),
    )
    monkeypatch.setattr(cli, "NEWS_PATH", news_path)
    monkeypatch.setattr(cli, "read_news", lambda path: pd.DataFrame())
    monkeypatch.setattr(cli, "validate_news", lambda news: invalid_news)
    monkeypatch.setattr(cli, "FILINGS_PATH", tmp_path / "filings.parquet")
    monkeypatch.setattr(cli, "FILING_CHUNKS_PATH", tmp_path / "filing_chunks.parquet")

    result = runner.invoke(cli.app, ["validate"])

    assert result.exit_code == 1
    assert "ERROR: Found 1 news items with an empty title" in result.output


def test_evaluate_gold_cli_passes_gold_file(monkeypatch, tmp_path):
    gold = tmp_path / "gold.jsonl"
    gold.write_text("", encoding="utf-8")
    seen: dict[str, object] = {}

    def fake(root, limit, include_dense, frozen=True, split="all", gold_file=None):
        seen["gold_file"] = gold_file
        return {"variants": {}}

    monkeypatch.setattr(cli, "run_gold_evaluation", fake)

    result = runner.invoke(cli.app, ["evaluate-gold", "--gold-file", str(gold)])

    assert result.exit_code == 0
    assert seen["gold_file"] == gold


def test_evaluate_gold_cli_rejects_missing_gold_file(tmp_path):
    result = runner.invoke(
        cli.app, ["evaluate-gold", "--gold-file", str(tmp_path / "missing.jsonl")]
    )

    assert result.exit_code != 0
    assert "Gold file not found" in result.output


def _patch_index_paths(monkeypatch, tmp_path):
    chunks_path = tmp_path / "retrieval_chunks.parquet"
    sources_path = tmp_path / "chunk_sources.parquet"
    monkeypatch.setattr(cli, "RETRIEVAL_CHUNKS_PATH", chunks_path)
    monkeypatch.setattr(cli, "CHUNK_SOURCES_PATH", sources_path)
    monkeypatch.setattr(cli, "FILINGS_PATH", tmp_path / "filings.parquet")
    monkeypatch.setattr(cli, "FILING_CHUNKS_PATH", tmp_path / "filing_chunks.parquet")
    monkeypatch.setattr(cli, "NEWS_PATH", tmp_path / "news.parquet")
    monkeypatch.setattr(
        cli,
        "build_deferred_esef_corpus",
        lambda root, existing_source_record_ids: ([], [], [], 0.0),
    )
    monkeypatch.setattr(cli, "_write_deferred_index_report", lambda *args, **kwargs: None)
    monkeypatch.setattr(cli, "upsert_retrieval_chunks", lambda chunks, path: len(chunks))
    monkeypatch.setattr(cli, "upsert_chunk_sources", lambda sources, path: len(sources))
    chunks_path.write_bytes(b"existing")
    pd.DataFrame({"source_record_id": ["F1", "news:n1"]}).to_parquet(sources_path)
    pd.DataFrame({"filing_id": ["F1", "F2", "F2"]}).to_parquet(tmp_path / "filing_chunks.parquet")
    pd.DataFrame({"uuid": ["n1", "n2"]}).to_parquet(tmp_path / "news.parquet")
    return chunks_path, sources_path


def test_index_chunks_adds_unindexed_filings_and_news(monkeypatch, tmp_path):
    chunks_path, _ = _patch_index_paths(monkeypatch, tmp_path)
    calls = []

    def fake_build(root, **kwargs):
        calls.append(kwargs)
        return ["chunk"], ["source"]

    monkeypatch.setattr(cli, "build_full_corpus", fake_build)

    result = runner.invoke(cli.app, ["index-chunks"])

    assert result.exit_code == 0, result.output
    assert calls == [{"filing_ids": {"F2"}, "news_ids": {"n2"}, "include_staged": False}]
    assert "Indexing 1 new filings and 1 new news items." in result.output
    assert chunks_path.is_file()


def test_index_chunks_rebuild_replaces_existing_index(monkeypatch, tmp_path):
    chunks_path, sources_path = _patch_index_paths(monkeypatch, tmp_path)
    calls = []

    def fake_build(root, **kwargs):
        calls.append(kwargs)
        return ["chunk"], ["source"]

    monkeypatch.setattr(cli, "build_full_corpus", fake_build)

    result = runner.invoke(cli.app, ["index-chunks", "--rebuild"])

    assert result.exit_code == 0, result.output
    assert calls == [{}]
    assert not chunks_path.exists()
    assert not sources_path.exists()
