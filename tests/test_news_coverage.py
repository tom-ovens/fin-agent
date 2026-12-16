from datetime import UTC, date, datetime

from finagent.news.coverage import read_news_coverage, record_news_coverage


def test_news_coverage_stores_status_and_source_failures(tmp_path):
    path = tmp_path / "news-coverage.sqlite3"
    coverage = record_news_coverage(
        path,
        date(2026, 11, 12),
        "partial",
        ingested_at=datetime(2026, 11, 12, 15, 30, tzinfo=UTC),
        successful_sources=["les_echos_finance_marches"],
        failed_sources=["amf_feed_21"],
    )

    assert coverage.status == "partial"
    assert coverage.successful_sources == ["les_echos_finance_marches"]
    assert coverage.failed_sources == ["amf_feed_21"]


def test_news_coverage_full_is_not_downgraded_by_partial_refresh(tmp_path):
    path = tmp_path / "news-coverage.sqlite3"
    target = date(2026, 11, 12)
    record_news_coverage(
        path,
        target,
        "full",
        ingested_at=datetime(2026, 11, 12, 23, 30, tzinfo=UTC),
        successful_sources=["les_echos_finance_marches"],
    )

    coverage = record_news_coverage(
        path,
        target,
        "partial",
        ingested_at=datetime(2026, 11, 13, 10, 0, tzinfo=UTC),
        successful_sources=["les_echos_finance_marches"],
    )

    assert coverage.status == "full"


def test_news_coverage_defaults_to_none(tmp_path):
    coverage = read_news_coverage(
        tmp_path / "news-coverage.sqlite3",
        date(2026, 11, 12),
    )

    assert coverage.status == "none"
