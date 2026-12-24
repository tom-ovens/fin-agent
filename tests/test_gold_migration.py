import pandas as pd

from finagent.retrieval.gold_migration import (
    GoldPassage,
    migrate_gold,
    token_shares,
)

OLD_TEXT = (
    "Q1 2026 revenue reached 7,123 million euros, up 10.8% at constant exchange rates. "
    "Professional Solutions and Direct to Consumer both grew double digit."
)


def _corpus() -> tuple[pd.DataFrame, pd.DataFrame]:
    chunks = pd.DataFrame(
        {
            "chunk_id": ["chunk:new-head", "chunk:new-tail", "chunk:other", "chunk:tiny"],
            "text": [
                (
                    "Q1 2026 REVENUE\nQ1 2026 revenue reached 7,123 million euros, up 10.8% at "
                    "constant exchange rates."
                ),
                "Professional Solutions and Direct to Consumer both grew double digit.",
                "Board composition and governance changes approved by the annual meeting.",
                "Q1 2026",
            ],
        }
    )
    sources = pd.DataFrame(
        {
            "chunk_id": ["chunk:new-head", "chunk:new-tail", "chunk:other", "chunk:tiny"],
            "source_record_id": ["F1", "F1", "F1", "F1"],
            "source_locator": ["F1#p1", "F1#p1", "F1#p1", "F1#p1"],
        }
    )
    return chunks, sources


def test_token_shares_ignore_case_and_accents():
    new_in_old, old_in_new = token_shares("Chiffre d'affaires élevé", "CHIFFRE D'AFFAIRES ELEVE")

    assert new_in_old == 1.0
    assert old_in_new == 1.0


def test_migrate_gold_maps_split_passages_and_reports_lost_ids():
    chunks, sources = _corpus()
    passages = {
        "chunk:old": GoldPassage(
            gold_id="chunk:old",
            source_record_id="F1",
            page_number=1,
            text=OLD_TEXT,
            chunker_ref="old",
        ),
        "chunk:old-other-page": GoldPassage(
            gold_id="chunk:old-other-page",
            source_record_id="F1",
            page_number=9,
            text=OLD_TEXT,
            chunker_ref="old",
        ),
    }
    questions = [
        {
            "id": "q1",
            "version": "gold-v1",
            "gold_chunk_ids": ["chunk:old", "chunk:old-other-page", "chunk:no-snapshot"],
        },
        {"id": "q2", "version": "gold-v1", "gold_chunk_ids": ["chunk:new-head"]},
    ]

    migrated, mappings = migrate_gold(
        questions,
        passages,
        chunks,
        sources,
        version="gold-v1.1",
        migrated_at="2026-12-23",
    )

    assert set(migrated[0]["gold_chunk_ids"]) == {"chunk:new-head", "chunk:new-tail"}
    assert migrated[0]["migrated_from_gold_chunk_ids"] == questions[0]["gold_chunk_ids"]
    assert migrated[0]["version"] == "gold-v1.1"
    assert migrated[0]["mapping_reviewed"] is False
    assert migrated[1]["gold_chunk_ids"] == ["chunk:new-head"]
    statuses = {(item.question_id, item.gold_id): item.status for item in mappings}
    assert statuses[("q1", "chunk:old")] == "mapped"
    assert statuses[("q1", "chunk:old-other-page")] == "lost"
    assert statuses[("q1", "chunk:no-snapshot")] == "lost"
    assert statuses[("q2", "chunk:new-head")] == "kept"
    mapped_ids = {item.chunk_id for item in mappings[0].mapped}
    assert "chunk:other" not in mapped_ids
    assert "chunk:tiny" not in mapped_ids
    assert questions[0]["gold_chunk_ids"][0] == "chunk:old"


def test_migrate_gold_cli_writes_new_set_and_keeps_source(monkeypatch, tmp_path):
    from typer.testing import CliRunner

    from finagent import cli
    from finagent.retrieval.gold_migration import write_jsonl

    monkeypatch.chdir(tmp_path)
    chunks, sources = _corpus()
    chunks = chunks.assign(parent_chunk_ids='["F1#p1#c0"]')
    (tmp_path / "data/parquet").mkdir(parents=True)
    monkeypatch.setattr(cli, "read_retrieval_chunks", lambda path: chunks)
    monkeypatch.setattr(cli, "read_chunk_sources", lambda path: sources)
    for name in ("retrieval_chunks.parquet", "chunk_sources.parquet"):
        (tmp_path / "data/parquet" / name).write_bytes(b"")
    source = tmp_path / "gold.jsonl"
    write_jsonl(source, [{"id": "q1", "version": "gold-v1", "gold_chunk_ids": ["chunk:old"]}])
    before = source.read_text(encoding="utf-8")
    passages = tmp_path / "passages.jsonl"
    passage = GoldPassage(
        gold_id="chunk:old", source_record_id="F1", page_number=1, text=OLD_TEXT, chunker_ref="old"
    )
    write_jsonl(passages, [passage.model_dump()])

    result = CliRunner().invoke(
        cli.app,
        [
            "migrate-gold",
            "--passages",
            str(passages),
            "--source",
            str(source),
            "--output",
            str(tmp_path / "out.jsonl"),
            "--mapping",
            str(tmp_path / "mapping.jsonl"),
            "--report",
            str(tmp_path / "report.md"),
        ],
    )

    assert result.exit_code == 0, result.output
    assert "1 mapped" in result.output
    assert source.read_text(encoding="utf-8") == before
    assert "chunk:new-head" in (tmp_path / "out.jsonl").read_text(encoding="utf-8")
    assert "## q1" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_migrate_gold_cli_refuses_to_overwrite_source(tmp_path, monkeypatch):
    from typer.testing import CliRunner

    from finagent import cli

    monkeypatch.chdir(tmp_path)
    (tmp_path / "data/parquet").mkdir(parents=True)
    for name in ("retrieval_chunks.parquet", "chunk_sources.parquet"):
        (tmp_path / "data/parquet" / name).write_bytes(b"")
    gold = tmp_path / "gold.jsonl"
    gold.write_text("", encoding="utf-8")

    result = CliRunner().invoke(
        cli.app,
        ["migrate-gold", "--passages", str(gold), "--source", str(gold), "--output", str(gold)],
    )

    assert result.exit_code != 0
    assert "must differ" in result.output
