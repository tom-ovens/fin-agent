"""Map reviewed Gold passages from an older chunker onto the current retrieval chunks.

Gold labels point at passage IDs, and passage IDs change whenever chunking or text
extraction changes. A frozen snapshot of each Gold passage's text and location lets
the labels follow the evidence: a current passage from the same source page is
mapped when most of its tokens lie inside the old passage, or when it contains most
of the old passage. Every mapping is reported so that a reviewer can check it.
"""

import json
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel

MIN_SHARED_SHARE = 0.8
MIN_CANDIDATE_TOKENS = 8
REVIEW_SHARE = 0.5

MappingStatus = Literal["kept", "mapped", "lost"]


class GoldPassage(BaseModel):
    """Frozen text and location of one Gold passage, as indexed by the old chunker."""

    gold_id: str
    source_record_id: str
    page_number: int | None
    text: str
    chunker_ref: str


class MappedChunk(BaseModel):
    chunk_id: str
    new_in_old: float
    old_in_new: float


class GoldMapping(BaseModel):
    """How one Gold ID of one question is expressed in the current corpus."""

    question_id: str
    gold_id: str
    status: MappingStatus
    reason: str
    mapped: list[MappedChunk]
    near_misses: list[MappedChunk]


def _tokens(text: str) -> Counter[str]:
    folded = unicodedata.normalize("NFKD", text.casefold())
    folded = "".join(char for char in folded if not unicodedata.combining(char))
    return Counter(re.findall(r"[a-z0-9]+", folded))


def token_shares(old_text: str, new_text: str) -> tuple[float, float]:
    """Return (share of new tokens found in old, share of old tokens found in new)."""
    old_tokens = _tokens(old_text)
    new_tokens = _tokens(new_text)
    shared = sum((old_tokens & new_tokens).values())
    new_total = sum(new_tokens.values())
    old_total = sum(old_tokens.values())
    return (
        shared / new_total if new_total else 0.0,
        shared / old_total if old_total else 0.0,
    )


def _page_from_locator(locator: object) -> int | None:
    match = re.search(r"#p(\d+)", str(locator or ""))
    return int(match.group(1)) if match else None


def chunk_locations(chunks: pd.DataFrame, sources: pd.DataFrame) -> pd.DataFrame:
    """Return one row per (chunk, source record, page) with the chunk text."""
    located = sources[["chunk_id", "source_record_id", "source_locator"]].copy()
    located["page_number"] = located["source_locator"].map(_page_from_locator)
    texts = chunks[["chunk_id", "text"]].drop_duplicates("chunk_id")
    return located.merge(texts, on="chunk_id", how="inner")[
        ["chunk_id", "source_record_id", "page_number", "text"]
    ]


def map_gold_passage(
    question_id: str,
    gold_id: str,
    passage: GoldPassage | None,
    locations: pd.DataFrame,
    current_ids: set[str],
) -> GoldMapping:
    """Map one Gold ID to current chunks on the same source page."""
    if gold_id in current_ids:
        return GoldMapping(
            question_id=question_id,
            gold_id=gold_id,
            status="kept",
            reason="ID unchanged in the current corpus",
            mapped=[MappedChunk(chunk_id=gold_id, new_in_old=1.0, old_in_new=1.0)],
            near_misses=[],
        )
    if passage is None:
        return GoldMapping(
            question_id=question_id,
            gold_id=gold_id,
            status="lost",
            reason="no frozen passage text",
            mapped=[],
            near_misses=[],
        )

    same_source = locations["source_record_id"].astype(str).eq(passage.source_record_id)
    if passage.page_number is not None:
        same_source &= locations["page_number"].eq(passage.page_number)
    candidates = locations.loc[same_source].drop_duplicates("chunk_id")
    if candidates.empty:
        return GoldMapping(
            question_id=question_id,
            gold_id=gold_id,
            status="lost",
            reason="source page not in the current corpus",
            mapped=[],
            near_misses=[],
        )

    mapped: list[MappedChunk] = []
    near_misses: list[MappedChunk] = []
    for row in candidates.itertuples(index=False):
        text = str(row.text or "")
        if sum(_tokens(text).values()) < MIN_CANDIDATE_TOKENS:
            continue
        new_in_old, old_in_new = token_shares(passage.text, text)
        scored = MappedChunk(
            chunk_id=str(row.chunk_id),
            new_in_old=round(new_in_old, 3),
            old_in_new=round(old_in_new, 3),
        )
        if max(new_in_old, old_in_new) >= MIN_SHARED_SHARE:
            mapped.append(scored)
        elif max(new_in_old, old_in_new) >= REVIEW_SHARE:
            near_misses.append(scored)

    def order(item: MappedChunk) -> tuple[float, str]:
        return (-max(item.new_in_old, item.old_in_new), item.chunk_id)

    mapped.sort(key=order)
    near_misses.sort(key=order)
    return GoldMapping(
        question_id=question_id,
        gold_id=gold_id,
        status="mapped" if mapped else "lost",
        reason=(
            f"{len(mapped)} current passage(s) share at least {MIN_SHARED_SHARE:.0%} of tokens"
            if mapped
            else "no current passage on the page shares enough text"
        ),
        mapped=mapped,
        near_misses=near_misses,
    )


def migrate_gold(
    questions: Iterable[dict[str, object]],
    passages: dict[str, GoldPassage],
    chunks: pd.DataFrame,
    sources: pd.DataFrame,
    *,
    version: str,
    migrated_at: str,
) -> tuple[list[dict[str, object]], list[GoldMapping]]:
    """Return migrated questions and one mapping record per original Gold ID."""
    locations = chunk_locations(chunks, sources)
    current_ids = set(chunks["chunk_id"].astype(str))
    migrated: list[dict[str, object]] = []
    mappings: list[GoldMapping] = []
    for question in questions:
        question_id = str(question["id"])
        original = [str(value) for value in question.get("gold_chunk_ids") or []]
        new_ids: list[str] = []
        for gold_id in original:
            mapping = map_gold_passage(
                question_id, gold_id, passages.get(gold_id), locations, current_ids
            )
            mappings.append(mapping)
            new_ids.extend(item.chunk_id for item in mapping.mapped if item.chunk_id not in new_ids)
        migrated.append(
            {
                **question,
                "gold_chunk_ids": new_ids,
                "migrated_from_gold_chunk_ids": original,
                "migrated_from_version": question.get("version"),
                "version": version,
                "migrated_at": migrated_at,
                "mapping_reviewed": False,
            }
        )
    return migrated, mappings


def read_gold_passages(path: Path) -> dict[str, GoldPassage]:
    passages: dict[str, GoldPassage] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            passage = GoldPassage.model_validate_json(line)
            passages[passage.gold_id] = passage
    return passages


def write_jsonl(path: Path, rows: Iterable[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _excerpt(text: str, limit: int = 300) -> str:
    flat = " ".join(str(text).split())
    flat = flat.replace("|", "\\|")
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def render_mapping_report(
    mappings: list[GoldMapping],
    passages: dict[str, GoldPassage],
    chunk_texts: dict[str, str],
    *,
    source_version: str,
    target_version: str,
) -> str:
    """Render a Markdown review of every Gold mapping, grouped by question."""
    counts = Counter(item.status for item in mappings)
    questions = list(dict.fromkeys(item.question_id for item in mappings))
    lost_questions = [
        question_id
        for question_id in questions
        if all(item.status == "lost" for item in mappings if item.question_id == question_id)
    ]
    lines = [
        f"# Gold migration review: {source_version} -> {target_version}",
        "",
        "Generated by `finagent migrate-gold`. Each original Gold passage is matched to",
        f"current passages on the same source page when at least {MIN_SHARED_SHARE:.0%}",
        "of the tokens of one lie in the other. Near misses",
        f"({REVIEW_SHARE:.0%} to {MIN_SHARED_SHARE:.0%}) are listed but not used. The mapping is",
        "automatic and `mapping_reviewed` stays false until a reviewer checks it.",
        "",
        "| Status | Gold IDs |",
        "|---|---:|",
        *(f"| {status} | {counts.get(status, 0)} |" for status in ("kept", "mapped", "lost")),
        "",
        f"Questions with no usable Gold left: {len(lost_questions)}"
        + (f" ({', '.join(lost_questions)})." if lost_questions else "."),
        "",
    ]
    for question_id in questions:
        lines += [f"## {question_id}", ""]
        for item in (value for value in mappings if value.question_id == question_id):
            passage = passages.get(item.gold_id)
            lines.append(f"- `{item.gold_id}`: **{item.status}**, {item.reason}.")
            if passage is not None and item.status != "kept":
                lines.append(
                    f"  - Old ({passage.source_record_id}, page {passage.page_number}): "
                    f"{_excerpt(passage.text)}"
                )
            for label, values in (("mapped", item.mapped), ("near miss", item.near_misses)):
                if item.status == "kept":
                    break
                for value in values:
                    lines.append(
                        f"  - {label} `{value.chunk_id}` (new in old {value.new_in_old:.2f}, "
                        f"old in new {value.old_in_new:.2f}): "
                        f"{_excerpt(chunk_texts.get(value.chunk_id, ''), 200)}"
                    )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
