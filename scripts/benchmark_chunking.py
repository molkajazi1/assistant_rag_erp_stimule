"""Chunking benchmark (DevRoadmap Phase 4): which strategy helps retrieval most.

    docker compose run --rm backend python scripts/benchmark_chunking.py

Chunking is the only variable: same corpus, same provisional embedding model, same
retrieval config. Every strategy is re-indexed from scratch and run against every
golden question. Ambiguous questions are scored on their first turn (the candidate
records needed to ask the clarifying question, ARCHITECTURE.md §4c). Hybrid is the
configuration being benchmarked; dense-only and BM25-only are recorded alongside to
show what each half contributes.

Writes eval/reports/chunking_benchmark_results.json (raw numbers) and
eval/reports/chunking_benchmark_retrievals.md (retrieved text, for human review).
"""

import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

from erp_rag.indexing.embeddings import DEFAULT_EMBEDDING_MODEL, Embedder
from erp_rag.ingestion.chunking import CHUNKING_STRATEGIES, Chunk
from erp_rag.ingestion.loaders import load_chunks
from erp_rag.retrieval.hybrid_retriever import (
    CANDIDATES_PER_RETRIEVER,
    HybridIndex,
    build_hybrid_index,
    hybrid_search,
)
from erp_rag.retrieval.metrics import mean_scores, score_retrieval, take_word_budget

ROOT = Path(__file__).resolve().parent.parent
GOLDEN_PATH = ROOT / "eval" / "golden_dataset" / "qa_pairs.jsonl"
RESULTS_PATH = ROOT / "eval" / "reports" / "chunking_benchmark_results.json"
RETRIEVALS_PATH = ROOT / "eval" / "reports" / "chunking_benchmark_retrievals.md"
K_VALUES = (1, 3, 5, 10)
# Equal-context comparison: every strategy's hybrid ranking is cut at the same number of
# words, since chunk sizes differ ~13x between fixed-size and record-level.
WORD_BUDGETS = (250, 1000, 2000)
BUDGET_POOL = 400  # ranking depth to cut from: ~2,000 words of 15-word record chunks
REVIEW_TOP_N = 5
REVIEW_TEXT_CHARS = 300


def retrieve(index: HybridIndex, mode: str, question: str, k: int) -> list[Chunk]:
    if mode == "hybrid":
        return hybrid_search(index, question, top_k=k)
    retriever = index.dense if mode == "dense" else index.sparse
    return [index.chunks_by_id[chunk_id] for chunk_id in retriever.search(question, k)]


def main() -> None:
    golden = [json.loads(line) for line in GOLDEN_PATH.read_text(encoding="utf-8").splitlines()]
    embedder = Embedder(DEFAULT_EMBEDDING_MODEL)
    results: dict = {
        "embedding_model": DEFAULT_EMBEDDING_MODEL,
        "candidates_per_retriever": CANDIDATES_PER_RETRIEVER,
        "questions": len(golden),
        "strategies": {},
    }
    review: dict[str, dict[str, list[Chunk]]] = defaultdict(dict)

    for strategy in CHUNKING_STRATEGIES:
        chunks = load_chunks(strategy)
        started = time.perf_counter()
        index = build_hybrid_index(chunks, embedder, f"benchmark_{strategy}")
        build_seconds = time.perf_counter() - started

        modes: dict = {}
        latencies: list[float] = []
        per_question: dict = {}
        for mode in ("hybrid", "dense", "sparse"):
            by_k: dict = {}
            for k in K_VALUES:
                scores_by_type = defaultdict(list)
                for entry in golden:
                    timer = time.perf_counter()
                    retrieved = retrieve(index, mode, entry["question"], k)
                    if mode == "hybrid" and k == max(K_VALUES):
                        latencies.append(time.perf_counter() - timer)
                        review[entry["id"]][strategy] = retrieved[:REVIEW_TOP_N]
                    score = score_retrieval(retrieved, set(entry["expected_source_ids"]))
                    scores_by_type[entry["query_type"]].append(score)
                    scores_by_type["all"].append(score)
                    if mode == "hybrid":
                        per_question.setdefault(entry["id"], {})[f"recall@{k}"] = score.recall
                        per_question[entry["id"]][f"rr@{k}"] = score.reciprocal_rank
                by_k[f"@{k}"] = {qtype: mean_scores(s) for qtype, s in scores_by_type.items()}
            modes[mode] = by_k

        by_budget: dict = {}
        for budget in WORD_BUDGETS:
            scores_by_type = defaultdict(list)
            for entry in golden:
                ranked = hybrid_search(
                    index, entry["question"], top_k=BUDGET_POOL, candidates=BUDGET_POOL
                )
                score = score_retrieval(
                    take_word_budget(ranked, budget), set(entry["expected_source_ids"])
                )
                scores_by_type[entry["query_type"]].append(score)
                scores_by_type["all"].append(score)
            by_budget[f"{budget}_words"] = {
                qtype: mean_scores(s) for qtype, s in scores_by_type.items()
            }

        results["strategies"][strategy] = {
            "chunks": len(chunks),
            "index_build_seconds": round(build_seconds, 1),
            "hybrid_latency_p50_ms": round(statistics.median(latencies) * 1000, 1),
            "modes": modes,
            "hybrid_by_word_budget": by_budget,
            "per_question_hybrid": per_question,
        }
        hybrid_all = modes["hybrid"]["@10"]["all"]
        budget_all = by_budget[f"{max(WORD_BUDGETS)}_words"]["all"]
        print(
            f"{strategy:13} chunks={len(chunks):5} build={build_seconds:6.1f}s "
            f"recall@10={hybrid_all['recall']:.3f} mrr@10={hybrid_all['reciprocal_rank']:.3f} "
            f"recall@{max(WORD_BUDGETS)}words={budget_all['recall']:.3f}"
        )

    RESULTS_PATH.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    RETRIEVALS_PATH.write_text(_review_markdown(golden, review), encoding="utf-8")
    print(f"wrote {RESULTS_PATH.relative_to(ROOT)} and {RETRIEVALS_PATH.relative_to(ROOT)}")


def _review_markdown(golden: list[dict], review: dict[str, dict[str, list[Chunk]]]) -> str:
    lines = [
        "# Chunking benchmark: retrieved text",
        "",
        (
            f"Generated by `scripts/benchmark_chunking.py`. Top {REVIEW_TOP_N} hybrid results "
            f"per question and strategy; ✅ = the chunk contains an expected source record. "
            f"Chunk text is cut at {REVIEW_TEXT_CHARS} characters."
        ),
        "",
    ]
    for entry in golden:
        expected = set(entry["expected_source_ids"])
        shown = ", ".join(sorted(expected)[:8]) + (" ..." if len(expected) > 8 else "")
        lines += [
            f"## {entry['id']} ({entry['query_type']}): {entry['question']}",
            "",
            f"Expected records ({len(expected)}): {shown}",
            "",
        ]
        for strategy, chunks in review[entry["id"]].items():
            lines.append(f"**{strategy}**")
            lines.append("")
            for rank, chunk in enumerate(chunks, start=1):
                mark = "✅" if expected & set(chunk.source_ids) else "·"
                text = (
                    chunk.text
                    if len(chunk.text) <= REVIEW_TEXT_CHARS
                    else (chunk.text[:REVIEW_TEXT_CHARS] + " ...")
                )
                lines.append(f"{rank}. {mark} {text}")
            lines.append("")
    return "\n".join(lines)


if __name__ == "__main__":
    main()
