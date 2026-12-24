"""Freeze the text of Gold passages as an older chunker indexed them.

gold-v1 was labelled on passages built by the chunker at commit ba8ff88. This
script rebuilds those passages from the local raw filings with an older checkout
of finagent, then writes one JSON line per Gold ID that it can reproduce:
its source record, page and text. `finagent migrate-gold` uses that snapshot to
map the labels onto the current chunker. Optionally, the old corpus is written
too, so that the frozen baseline can be reproduced.

Usage (from the repository root; nothing in the repository's data is modified):

    git worktree add --detach <old_dir> ba8ff88
    uv run python scripts/snapshot_gold_passages.py --old-src <old_dir>/src \
        --work-dir <scratch_dir> --output data/eval/gold_v1_passages.jsonl
"""

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--old-src", type=Path, required=True, help="src/ of the old checkout")
    parser.add_argument("--work-dir", type=Path, required=True, help="scratch root for old data")
    parser.add_argument("--gold", type=Path, default=Path("data/eval/frozen_gold_v1.jsonl"))
    parser.add_argument("--filings", type=Path, default=Path("data/parquet/filings.parquet"))
    parser.add_argument("--output", type=Path, default=Path("data/eval/gold_v1_passages.jsonl"))
    parser.add_argument("--chunker-ref", default="ba8ff88")
    return parser.parse_args()


def _page(locator: object) -> int | None:
    match = re.search(r"#p(\d+)", str(locator or ""))
    return int(match.group(1)) if match else None


def main() -> None:
    args = _parse_args()
    sys.path.insert(0, str(args.old_src.resolve()))
    from finagent.filings.models import Filing
    from finagent.filings.pdf import chunk_filing_pages, extract_pdf_pages
    from finagent.retrieval.ingestion import build_full_corpus

    gold_rows = [
        json.loads(line)
        for line in args.gold.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    gold_ids = {str(value) for row in gold_rows for value in row["gold_chunk_ids"]}
    tickers = {str(row["ticker"]) for row in gold_rows if row.get("ticker")}

    filings = pd.read_parquet(args.filings)
    selected = filings.loc[
        filings["ticker"].isin(tickers)
        & filings["extraction_status"].eq("extracted")
        & filings["media_type"].eq("application/pdf")
    ]
    fields = set(Filing.model_fields)
    page_chunks: list[dict[str, object]] = []
    for record in selected.to_dict("records"):
        data = {
            key: (None if not isinstance(value, (list, dict)) and pd.isna(value) else value)
            for key, value in record.items()
            if key in fields
        }
        if isinstance(data.get("license_attribution"), str):
            data["license_attribution"] = json.loads(data["license_attribution"])
        pages = extract_pdf_pages(Path(str(record["raw_path"])))
        page_chunks += [chunk.model_dump() for chunk in chunk_filing_pages(Filing(**data), pages)]

    parquet_dir = args.work_dir / "data/parquet"
    parquet_dir.mkdir(parents=True, exist_ok=True)
    old_page_chunks = pd.DataFrame(page_chunks)
    old_page_chunks.to_parquet(parquet_dir / "filing_chunks.parquet")
    selected.to_parquet(parquet_dir / "filings.parquet")
    chunks, sources = build_full_corpus(args.work_dir, include_staged=False)
    old_chunks = pd.DataFrame([chunk.model_dump() for chunk in chunks])
    old_sources = pd.DataFrame([source.model_dump() for source in sources])
    old_chunks.to_parquet(parquet_dir / "retrieval_chunks.parquet")
    old_sources.to_parquet(parquet_dir / "chunk_sources.parquet")

    snapshot: dict[str, dict[str, object]] = {}
    texts = dict(zip(old_chunks["chunk_id"], old_chunks["text"], strict=True))
    for row in old_sources.itertuples(index=False):
        if row.chunk_id in gold_ids and row.chunk_id not in snapshot:
            snapshot[row.chunk_id] = {
                "gold_id": row.chunk_id,
                "source_record_id": str(row.source_record_id),
                "page_number": _page(row.source_locator),
                "text": str(texts[row.chunk_id]),
                "chunker_ref": args.chunker_ref,
            }
    for row in old_page_chunks.itertuples(index=False):
        parent_id = f"{row.filing_id}#p{int(row.page_number)}#c{int(row.chunk_index)}"
        if parent_id in gold_ids and parent_id not in snapshot:
            snapshot[parent_id] = {
                "gold_id": parent_id,
                "source_record_id": str(row.filing_id),
                "page_number": int(row.page_number),
                "text": str(row.text),
                "chunker_ref": args.chunker_ref,
            }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="\n") as handle:
        for gold_id in sorted(snapshot):
            handle.write(json.dumps(snapshot[gold_id], ensure_ascii=False) + "\n")
    missing = sorted(gold_ids - set(snapshot))
    print(f"Old corpus: {len(old_chunks)} passages from {len(selected)} filings.")
    print(f"Snapshot: {len(snapshot)} of {len(gold_ids)} Gold IDs reproduced.")
    for gold_id in missing:
        print(f"  not reproduced: {gold_id}")


if __name__ == "__main__":
    main()
