"""Full-corpus pilot evaluation and failure-review generation."""

import hashlib
import json
import re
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
from finagent.retrieval.query import build_multi_queries, parse_reporting_period
from finagent.retrieval.search import (
    bm25_search,
    dense_search,
    multi_query_fusion,
    period_rerank,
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
    embeddings = (
        read_chunk_embeddings(embeddings_path) if embeddings_path.is_file() else pd.DataFrame()
    )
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
        queries = build_multi_queries(
            str(question["question"]),
            ticker=ticker,
            reporting_period=parse_reporting_period(str(question["question"])),
        )
        multi_bm25_rankings = [bm25_search(selected, query, limit=10) for query in queries]
        multi_query_bm25 = multi_query_fusion(
            multi_bm25_rankings,
            k=60,
            limit=10,
        )

        variants[question["id"]] = {
            "bm25": bm25,
            "dense_small": dense_small,
            "dense_large": dense_large,
            "hybrid_small": hybrid_small,
            "hybrid_large": hybrid_large,
            "multi_query_bm25": multi_query_bm25,
        }

    return {
        "questions": questions,
        "chunks": chunks,
        "embeddings": embeddings,
        "gold_presence": gold_presence,
        "variants": variants,
    }


def resolve_gold_to_ranked_ids(
    questions: list[dict[str, object]],
    chunks: pd.DataFrame,
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Express each question's Gold IDs at the granularity that rankings return.

    Rankings return parent IDs (``filing#pN#cK``), while reviewed Gold sets can mix
    parent IDs with passage IDs (``chunk:<hash>``). A passage ID is replaced by its
    parent IDs; a parent ID is kept. IDs found in neither form are kept unchanged
    and counted as unresolved, so missing corpus coverage stays visible.
    """
    parents_by_chunk = {
        str(chunk_id): _parse_parents(parents)
        for chunk_id, parents in zip(chunks["chunk_id"], chunks["parent_chunk_ids"], strict=True)
    }
    known_parents = {parent for parents in parents_by_chunk.values() for parent in parents}
    counts = {"gold_ids": 0, "resolved": 0, "unresolved": 0}
    resolved_questions: list[dict[str, object]] = []
    for question in questions:
        ranked_ids: list[str] = []
        for gold_id in (str(value) for value in question.get("gold_chunk_ids") or []):
            counts["gold_ids"] += 1
            if gold_id in known_parents:
                candidates = [gold_id]
                counts["resolved"] += 1
            elif parents_by_chunk.get(gold_id):
                candidates = parents_by_chunk[gold_id]
                counts["resolved"] += 1
            else:
                candidates = [gold_id]
                counts["unresolved"] += 1
            ranked_ids.extend(value for value in candidates if value not in ranked_ids)
        resolved_questions.append({**question, "gold_chunk_ids": ranked_ids})
    return resolved_questions, counts


def run_gold_evaluation(
    root: Path,
    *,
    limit: int = 10,
    include_dense: bool = True,
    frozen: bool = True,
    split: str = "all",
    gold_file: Path | None = None,
) -> dict[str, object]:
    """Run a cached-only Gold evaluation without creating embeddings or paid calls.

    ``gold_file`` overrides the question set chosen by ``frozen``.
    """
    chunks_path = root / "data/parquet/retrieval_chunks.parquet"
    embeddings_path = root / "data/parquet/chunk_embeddings.parquet"
    if gold_file is not None:
        questions_path = gold_file
    elif frozen:
        questions_path = root / "data/eval/frozen_gold_v1.jsonl"
    else:
        questions_path = root / "data/eval/pilot_questions.jsonl"
    chunks = read_retrieval_chunks(chunks_path)
    embeddings = (
        read_chunk_embeddings(embeddings_path) if embeddings_path.is_file() else pd.DataFrame()
    )
    questions = [
        json.loads(line)
        for line in questions_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if split != "all":
        questions = [
            question for question in questions if str(question.get("split") or "all") == split
        ]
    questions, gold_resolution = resolve_gold_to_ranked_ids(questions, chunks)
    cache = EmbeddingCache(root / "data/cache/embeddings")
    variants: dict[str, dict[str, object]] = {}
    dense_available = include_dense and not embeddings.empty
    try:
        for question in questions:
            ticker = str(question.get("ticker") or "")
            as_of = (
                date.fromisoformat(str(question["as_of_date"]))
                if question.get("as_of_date")
                else None
            )
            selected = prefilter_chunks(
                chunks,
                ticker=ticker,
                as_of=as_of,
                include_untagged=False,
            )
            reporting_period = parse_reporting_period(str(question["question"]))
            question_years = [
                int(value) for value in re.findall(r"20\d{2}", str(question["question"]))
            ]
            if question_years:
                target_year = question_years[0]
                start_year = min(question_years)
                end_year = max(question_years)
                selected = selected.loc[
                    pd.to_datetime(
                        selected["published_at"], utc=True, errors="coerce"
                    ).dt.year.between(min(start_year, target_year), end_year)
                ]
            queries = build_multi_queries(
                str(question["question"]),
                ticker=ticker,
                reporting_period=reporting_period,
            )
            bm25 = bm25_search(selected, str(question["question"]), limit=limit)
            multi_bm25_rankings = [bm25_search(selected, query, limit=limit) for query in queries]
            multi_bm25 = multi_query_fusion(
                multi_bm25_rankings,
                k=60,
                limit=limit,
            )
            row_variants: dict[str, object] = {
                "bm25": bm25,
                "multi_query_bm25": multi_bm25,
            }
            if dense_available:
                small_embeddings = embeddings.loc[embeddings["model_id"].eq(SMALL_MODEL)]
                bm25_dense_rankings: list[list[dict[str, object]]] = []
                dense_rankings: list[list[dict[str, object]]] = []
                for query in queries:
                    query_hash = hashlib.sha256(query.strip().encode("utf-8")).hexdigest()
                    vector = cache.get(SMALL_MODEL, query_hash)
                    if vector is None:
                        continue
                    dense_rankings.append(
                        dense_search(
                            selected,
                            small_embeddings,
                            vector,
                            limit=limit,
                        )
                    )
                if dense_rankings:
                    bm25_dense_rankings = multi_bm25_rankings + dense_rankings
                    row_variants["multi_query_hybrid"] = multi_query_fusion(
                        bm25_dense_rankings,
                        k=60,
                        limit=limit,
                    )
            row_variants["period_rerank_bm25"] = period_rerank(
                bm25,
                str(question["question"]),
                reporting_period,
                limit=limit,
            )
            row_variants["period_rerank_multi"] = period_rerank(
                multi_bm25,
                str(question["question"]),
                reporting_period,
                limit=limit,
            )
            if "multi_query_hybrid" in row_variants:
                row_variants["period_rerank_hybrid"] = period_rerank(
                    list(row_variants["multi_query_hybrid"]),
                    str(question["question"]),
                    reporting_period,
                    limit=limit,
                )
            variants[str(question["id"])] = row_variants
    finally:
        cache.close()
    report = calculate_gold_metrics(questions, variants)
    report["gold_resolution"] = gold_resolution
    return report


def _dcg(relevant_ranks: list[int]) -> float:
    import math

    return sum(1.0 / math.log2(rank + 1) for rank in relevant_ranks)


def calculate_gold_metrics(
    questions: list[dict[str, object]],
    variants: dict[str, dict[str, object]],
) -> dict[str, object]:
    """Calculate Gold-only retrieval metrics for each available variant."""
    variant_names = sorted(
        {name for question_variants in variants.values() for name in question_variants}
    )
    by_variant: dict[str, object] = {}
    per_question: dict[str, dict[str, dict[str, object]]] = {}
    import math

    for variant_name in variant_names:
        answerable = [question for question in questions if question.get("gold_chunk_ids")]
        hit1 = recall5 = recall10 = mrr = ndcg10 = 0.0
        per_question[variant_name] = {}
        filter_violations = 0
        empty_gold_with_candidates = 0

        for question in answerable:
            gold = {str(value) for value in question["gold_chunk_ids"]}
            ranking = variants[str(question["id"])].get(variant_name, [])
            ids = [str(result["doc_id"]) for result in ranking]
            ranks = [rank for rank, doc_id in enumerate(ids[:10], start=1) if doc_id in gold]
            first = ranks[0] if ranks else None
            question_hit1 = float(bool(ranks and ranks[0] == 1))
            question_recall5 = len(set(ids[:5]) & gold) / len(gold)
            question_recall10 = len(set(ids[:10]) & gold) / len(gold)
            question_mrr = 1.0 / first if first is not None else 0.0
            ideal_dcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, len(gold) + 1))
            question_ndcg10 = _dcg(ranks) / ideal_dcg if ideal_dcg else 0.0

            hit1 += question_hit1
            recall5 += question_recall5
            recall10 += question_recall10
            mrr += question_mrr
            ndcg10 += question_ndcg10
            per_question[variant_name][str(question["id"])] = {
                "hit1": question_hit1,
                "recall5": question_recall5,
                "recall10": question_recall10,
                "mrr": question_mrr,
                "ndcg10": question_ndcg10,
                "ranked_gold": ranks,
            }

            ticker = question.get("ticker")
            cutoff = question.get("as_of_date")
            for result in ranking:
                if ticker and result.get("ticker") not in (None, ticker):
                    filter_violations += 1
                published = result.get("published_at")
                if cutoff and published is not None and str(published)[:10] > str(cutoff):
                    filter_violations += 1

        count = len(answerable)
        empty_gold = [
            str(question["id"])
            for question in questions
            if not question.get("gold_chunk_ids")
            and variants[str(question["id"])].get(variant_name, [])
        ]
        empty_gold_with_candidates = len(empty_gold)
        by_variant[variant_name] = {
            "n": count,
            "hit1": hit1 / count if count else None,
            "recall5": recall5 / count if count else None,
            "recall10": recall10 / count if count else None,
            "mrr": mrr / count if count else None,
            "ndcg10": ndcg10 / count if count else None,
            "filter_violations": filter_violations,
            "empty_gold_with_candidates": empty_gold_with_candidates,
        }
    return {
        "variants": by_variant,
        "per_question": per_question,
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
        "multi_query_bm25",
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
            "multi_query_bm25",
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
            "multi_query_bm25",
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
