"""Full-corpus pilot evaluation and failure-review generation."""

import hashlib
import json
from collections import defaultdict
from datetime import date
from pathlib import Path

import pandas as pd

from finagent.retrieval.embeddings import (
    LARGE_MODEL,
    SMALL_MODEL,
    EmbeddingCache,
    OpenAIEmbeddingProvider,
)
from finagent.retrieval.search import (
    bm25_search,
    dense_search,
    prefilter_chunks,
    reciprocal_rank_fusion,
)
from finagent.retrieval.storage import read_chunk_embeddings, read_retrieval_chunks


def _parse_parents(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if hasattr(value, "tolist"):
        converted = value.tolist()
        if isinstance(converted, list):
            return [str(item) for item in converted]
    if isinstance(value, str):
        try:
            converted = json.loads(value)
            if isinstance(converted, list):
                return [str(item) for item in converted]
        except json.JSONDecodeError:
            pass
    return []


def _first_text(chunks: pd.DataFrame, parent_ids: list[str]) -> str:
    for parent_id in parent_ids:
        match = chunks[
            chunks["parent_chunk_ids"].map(
                lambda value, expected=parent_id: expected in _parse_parents(value)
            )
        ]
        if not match.empty:
            return str(match.iloc[0]["text"]).replace("\n", " ")[:200]
    return ""


def _language(chunks: pd.DataFrame, parent_ids: list[str]) -> str:
    for parent_id in parent_ids:
        match = chunks[
            chunks["parent_chunk_ids"].map(
                lambda value, expected=parent_id: expected in _parse_parents(value)
            )
        ]
        if not match.empty:
            return str(match.iloc[0]["language"])
    return "unknown"


def _page(parent_id: str) -> str:
    marker = "#p"
    if marker not in parent_id:
        return "n/a"
    tail = parent_id.split(marker, 1)[1]
    return tail.split("#", 1)[0]


def run_pilot_evaluation(root: Path) -> dict[str, object]:
    chunks_path = root / "data/parquet/retrieval_chunks.parquet"
    embeddings_path = root / "data/parquet/chunk_embeddings.parquet"
    questions_path = root / "data/eval/pilot_questions.jsonl"
    cache_dir = root / "data/cache/embeddings"

    chunks = read_retrieval_chunks(chunks_path)
    embeddings = read_chunk_embeddings(embeddings_path)
    questions = [
        json.loads(line)
        for line in questions_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    all_parent_ids = {
        parent_id for value in chunks["parent_chunk_ids"] for parent_id in _parse_parents(value)
    }
    gold_presence = []
    for question in questions:
        gold = [str(value) for value in question["gold_chunk_ids"]]
        gold_presence.append(
            {
                "id": question["id"],
                "gold": gold,
                "inside": [value for value in gold if value in all_parent_ids],
                "outside": [value for value in gold if value not in all_parent_ids],
            }
        )

    provider = OpenAIEmbeddingProvider()
    cache = EmbeddingCache(cache_dir)
    query_vectors: dict[str, dict[str, list[float]]] = defaultdict(dict)
    for model_id in (SMALL_MODEL, LARGE_MODEL):
        for question in questions:
            query = str(question["question"])
            content_hash = hashlib.sha256(query.strip().encode("utf-8")).hexdigest()
            vector = cache.get(model_id, content_hash)
            if vector is None:
                vectors, prompt_tokens = provider.embed(model_id, [query])
                vector = vectors[0]
                cache.put(model_id, content_hash, vector)
                cache.record_usage(model_id, prompt_tokens)
                cache.commit()
            query_vectors[model_id][question["id"]] = vector
    cache.close()

    variants: dict[str, dict[str, object]] = {}
    for question in questions:
        ticker = question.get("ticker")
        as_of = (
            date.fromisoformat(str(question["as_of_date"])) if question.get("as_of_date") else None
        )
        selected = prefilter_chunks(
            chunks,
            ticker=ticker,
            as_of=as_of,
            include_untagged=False,
        )
        bm25 = bm25_search(selected, str(question["question"]), limit=10)

        dense_small = dense_search(
            selected,
            embeddings.loc[embeddings["model_id"].eq(SMALL_MODEL)],
            query_vectors[SMALL_MODEL][question["id"]],
            limit=10,
        )
        hybrid_small = reciprocal_rank_fusion(
            bm25,
            dense_small,
            k=60,
            limit=10,
        )

        dense_large = dense_search(
            selected,
            embeddings.loc[embeddings["model_id"].eq(LARGE_MODEL)],
            query_vectors[LARGE_MODEL][question["id"]],
            limit=10,
        )
        hybrid_large = reciprocal_rank_fusion(
            bm25,
            dense_large,
            k=60,
            limit=10,
        )

        variants[question["id"]] = {
            "bm25": bm25,
            "dense_small": dense_small,
            "dense_large": dense_large,
            "hybrid_small": hybrid_small,
            "hybrid_large": hybrid_large,
        }

    return {
        "questions": questions,
        "chunks": chunks,
        "embeddings": embeddings,
        "gold_presence": gold_presence,
        "variants": variants,
    }


def calculate_metrics(
    questions: list[dict[str, object]],
    variants: dict[str, dict[str, object]],
) -> dict[str, object]:
    variant_names = (
        "bm25",
        "dense_small",
        "dense_large",
        "hybrid_small",
        "hybrid_large",
    )
    by_variant: dict[str, object] = {}
    for variant_name in variant_names:
        answerable = [question for question in questions if question["gold_chunk_ids"]]
        total_hit = total_r5 = total_r10 = total_mrr = 0.0
        violations = 0
        empty_candidates = 0
        type_groups: dict[str, list[dict[str, float]]] = defaultdict(list)
        language_groups: dict[str, list[dict[str, float]]] = defaultdict(list)

        for question in questions:
            gold = {str(value) for value in question["gold_chunk_ids"]}
            ranking = variants[str(question["id"])][variant_name]
            ids = [str(result["doc_id"]) for result in ranking]
            if not gold:
                empty_candidates += int(bool(ranking))
                continue

            hit = int(bool(ids) and ids[0] in gold)
            recall5 = len(set(ids[:5]) & gold) / len(gold)
            recall10 = len(set(ids[:10]) & gold) / len(gold)
            first = next((index for index, value in enumerate(ids, start=1) if value in gold), None)
            mrr = 1 / first if first is not None else 0.0
            metric = {
                "hit": float(hit),
                "r5": recall5,
                "r10": recall10,
                "mrr": mrr,
            }
            type_groups[str(question["type"])].append(metric)
            language_groups[str(question["language"])].append(metric)
            total_hit += hit
            total_r5 += recall5
            total_r10 += recall10
            total_mrr += mrr

            ticker = question.get("ticker")
            cutoff = question.get("as_of_date")
            for result in ranking:
                if ticker and result.get("ticker") not in (None, ticker):
                    violations += 1
                if cutoff:
                    published = result.get("published_at")
                    if published is not None and str(published)[:10] > str(cutoff):
                        violations += 1

        count = len(answerable)
        by_variant[variant_name] = {
            "hit1": total_hit / count if count else None,
            "recall5": total_r5 / count if count else None,
            "recall10": total_r10 / count if count else None,
            "mrr": total_mrr / count if count else None,
            "filter_violations": violations,
            "empty_gold_with_candidates": empty_candidates,
            "by_type": _segment_metrics(type_groups),
            "by_language": _segment_metrics(language_groups),
        }
    return by_variant


def _segment_metrics(groups: dict[str, list[dict[str, float]]]) -> dict[str, dict[str, float]]:
    result = {}
    for name, values in sorted(groups.items()):
        count = len(values)
        result[name] = {
            "n": float(count),
            "hit1": sum(value["hit"] for value in values) / count,
            "recall5": sum(value["r5"] for value in values) / count,
            "recall10": sum(value["r10"] for value in values) / count,
            "mrr": sum(value["mrr"] for value in values) / count,
        }
    return result


def write_failure_review(root: Path, evaluation: dict[str, object]) -> tuple[Path, Path]:
    questions = evaluation["questions"]
    chunks = evaluation["chunks"]
    variants = evaluation["variants"]

    lines = [
        "# Phase 4-1 retrieval pilot: failure review",
        "",
        "This review covers the full indexed corpus. Gold labels remain unchanged.",
        "The default variant is `hybrid_small` (`k=60`).",
        "",
    ]
    proposals: list[dict[str, object]] = []

    for question in questions:
        gold = [str(value) for value in question["gold_chunk_ids"]]
        if not gold:
            continue
        ranking = variants[str(question["id"])]["hybrid_small"]
        ids = [str(result["doc_id"]) for result in ranking]
        if ids and ids[0] in set(gold):
            continue

        lines.extend(
            [
                f"## {question['id']}",
                "",
                str(question["question"]),
                "",
                "### Expected gold",
                "",
            ]
        )
        for gold_id in gold:
            lines.append(
                f"- `{gold_id}` | doc page `{_page(gold_id)}` | "
                f"language `{_language(chunks, [gold_id])}`"
            )
            lines.append(f"  {_first_text(chunks, [gold_id])}")
        lines.extend(["", "### Top results", ""])

        variant_names = (
            "bm25",
            "dense_small",
            "dense_large",
            "hybrid_small",
            "hybrid_large",
        )
        compact_equivalents: list[str] = []
        equivalent_ids: set[str] = set(gold)
        for variant_name in variant_names:
            lines.append(f"#### {variant_name}")
            lines.append("")
            for rank, result in enumerate(
                variants[str(question["id"])][variant_name][:3],
                start=1,
            ):
                doc_id = str(result["doc_id"])
                page = _page(doc_id)
                language = str(result.get("language") or "unknown")
                snippet = str(result.get("text") or "").replace("\n", " ")[:200]
                equivalent = _equivalent_reason(chunks, doc_id, gold)
                if equivalent:
                    compact_equivalents.append(f"{variant_name}:{doc_id} ({equivalent})")
                    equivalent_ids.add(doc_id)
                lines.append(
                    f"{rank}. `{doc_id}` | page `{page}` | language `{language}`"
                    f"{' | equivalent: ' + equivalent if equivalent else ''}"
                )
                lines.append(f"   {snippet}")
            lines.append("")

        lines.extend(
            [
                "Equivalent-gold column: "
                + (", ".join(compact_equivalents) if compact_equivalents else "none"),
                "",
                "Verdict (fill in): label wrong | other passage also valid | system failure | unclear",
                "",
                "",
            ]
        )
        proposals.append(
            {
                "id": f"{question['id']}-equivalent",
                "question_id": question["id"],
                "question": question["question"],
                "proposed_gold_chunk_ids": sorted(equivalent_ids),
                "notes": "Proposal is generated only for failure-review follow-up.",
                "reviewed": False,
            }
        )

    lines.extend(
        [
            "## Empty-gold abstention",
            "",
        ]
    )
    for question in questions:
        if question["gold_chunk_ids"]:
            continue
        lines.append(f"### {question['id']}")
        lines.append("")
        lines.append(str(question["question"]))
        lines.append("")
        for variant_name in (
            "bm25",
            "dense_small",
            "dense_large",
            "hybrid_small",
            "hybrid_large",
        ):
            ranking = variants[str(question["id"])][variant_name]
            top = ranking[0] if ranking else None
            if top:
                score = float(top["score"])
                bm25_rank = top.get("bm25_rank")
                dense_rank = top.get("dense_rank")
                lines.append(
                    f"- `{variant_name}` top `{top['doc_id']}`: "
                    f"score={score:.6f}, bm25_rank={bm25_rank or 'n/a'}, "
                    f"dense_rank={dense_rank or 'n/a'}"
                )
            else:
                lines.append(f"- `{variant_name}`: no candidate")
        lines.append("")
        lines.append(
            "Verdict (fill in): label wrong | other passage also valid | system failure | unclear"
        )
        lines.append("")

    report_path = root / "docs/eval_failure_review.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("\n".join(lines), encoding="utf-8")

    proposals_path = root / "data/eval/gold_proposals.jsonl"
    proposals_path.parent.mkdir(parents=True, exist_ok=True)
    proposals_path.write_text(
        "".join(json.dumps(proposal, ensure_ascii=False) + "\n" for proposal in proposals),
        encoding="utf-8",
    )
    return report_path, proposals_path


def _equivalent_reason(
    chunks: pd.DataFrame,
    candidate_id: str,
    gold_ids: list[str],
) -> str:
    candidate = chunks[
        chunks["parent_chunk_ids"].map(
            lambda value, expected=candidate_id: expected in _parse_parents(value)
        )
    ]
    if candidate.empty:
        return ""
    candidate_row = candidate.iloc[0]
    candidate_hash = candidate_row["chunk_content_hash"]
    candidate_attachment = candidate_row["attachment_hash"]

    for gold_id in gold_ids:
        if candidate_id == gold_id:
            return "same gold parent chunk"
        gold = chunks[
            chunks["parent_chunk_ids"].map(
                lambda value, expected=gold_id: expected in _parse_parents(value)
            )
        ]
        if gold.empty:
            continue
        gold_row = gold.iloc[0]
        if candidate_hash == gold_row["chunk_content_hash"]:
            return "same content hash"
        if (
            candidate_attachment
            and candidate_attachment == gold_row["attachment_hash"]
            and _page(candidate_id) == _page(gold_id)
        ):
            return "duplicate attachment, same page"
        if (
            isinstance(candidate_id, str)
            and isinstance(gold_id, str)
            and candidate_id.split("#p", 1)[0] == gold_id.split("#p", 1)[0]
            and _page(candidate_id) == _page(gold_id)
        ):
            return "same filing page"
    return ""
