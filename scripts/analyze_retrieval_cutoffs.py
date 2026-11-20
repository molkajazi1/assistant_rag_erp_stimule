"""Can the number of retrieved chunks be chosen per query instead of a fixed k?

    docker compose run --rm backend python scripts/analyze_retrieval_cutoffs.py

Exploratory companion to the chunking benchmark (eval/reports/chunking_benchmark.md,
"Dynamic cutoff"). For the record-based strategies it measures:
- the precision ceiling: the best chunk precision@k any retriever could reach, given
  how many records each golden question needs;
- oracle vs. fixed k: F1 (record precision x recall) with the best single k for every
  question, against the best k chosen per question. The gap is the most a perfect
  dynamic cutoff could gain;
- score separation: whether dense cosine scores of relevant chunks are high enough
  above irrelevant ones for a score threshold to work as that cutoff.
Indexes are embedded and temporary, so this never touches the chroma service.
"""

import json
import statistics
import tempfile
from pathlib import Path

import numpy as np

from erp_rag.indexing.embeddings import Embedder
from erp_rag.ingestion.loaders import load_chunks
from erp_rag.retrieval.hybrid_retriever import build_hybrid_index, hybrid_search
from erp_rag.retrieval.metrics import score_retrieval

ROOT = Path(__file__).resolve().parent.parent
GOLDEN_PATH = ROOT / "eval" / "golden_dataset" / "qa_pairs.jsonl"
STRATEGIES = ("record_level", "hierarchical")
MAX_K = 30
SCORED_DEPTH = 20  # dense ranks inspected for score separation
THRESHOLDS = (0.70, 0.75, 0.80)


def f1(precision: float, recall: float) -> float:
    return 2 * precision * recall / (precision + recall) if precision + recall else 0.0


def main() -> None:
    golden = [json.loads(line) for line in GOLDEN_PATH.read_text(encoding="utf-8").splitlines()]
    sizes = [len(entry["expected_source_ids"]) for entry in golden]
    print("Precision ceiling (best possible chunk precision@k, one record per chunk):")
    for k in (1, 3, 5, 10):
        print(f"  k={k:2}: {statistics.mean(min(size, k) / k for size in sizes):.2f}")

    embedder = Embedder()
    for strategy in STRATEGIES:
        index = build_hybrid_index(
            load_chunks(strategy), embedder, f"cutoffs_{strategy}", Path(tempfile.mkdtemp())
        )
        ids = list(index.chunks_by_id)
        vectors = np.array(embedder.embed_documents([index.chunks_by_id[i].text for i in ids]))

        f1_by_k: dict[int, list[float]] = {k: [] for k in range(1, MAX_K + 1)}
        oracle: list[float] = []
        relevant_scores: list[float] = []
        irrelevant_scores: list[float] = []
        for entry in golden:
            expected = set(entry["expected_source_ids"])
            ranked = hybrid_search(index, entry["question"], top_k=MAX_K)
            per_k = []
            for k in range(1, MAX_K + 1):
                score = score_retrieval(ranked[:k], expected)
                per_k.append(f1(score.record_precision, score.recall))
                f1_by_k[k].append(per_k[-1])
            oracle.append(max(per_k))

            similarities = vectors @ np.array(embedder.embed_query(entry["question"]))
            for i in np.argsort(-similarities)[:SCORED_DEPTH]:
                is_relevant = bool(expected & set(index.chunks_by_id[ids[i]].source_ids))
                (relevant_scores if is_relevant else irrelevant_scores).append(
                    float(similarities[i])
                )

        best_k = max(f1_by_k, key=lambda k: statistics.mean(f1_by_k[k]))
        fixed = "  ".join(f"F1@{k}={statistics.mean(f1_by_k[k]):.2f}" for k in (1, 3, 5, 10))
        print(f"\n{strategy}:")
        print(f"  fixed k: {fixed}  (best fixed k={best_k})")
        print(f"  oracle k per question: F1={statistics.mean(oracle):.2f}")
        for label, scores in (("relevant", relevant_scores), ("irrelevant", irrelevant_scores)):
            low, high = np.percentile(scores, 10), np.percentile(scores, 90)
            print(
                f"  dense cosine, {label:10} chunks in top {SCORED_DEPTH}: n={len(scores):3} "
                f"mean={np.mean(scores):.3f}  10th-90th percentile {low:.3f}-{high:.3f}"
            )
        for threshold in THRESHOLDS:
            kept_relevant = np.mean(np.array(relevant_scores) >= threshold)
            kept_irrelevant = np.mean(np.array(irrelevant_scores) >= threshold)
            print(
                f"  cosine >= {threshold:.2f} keeps {kept_relevant:4.0%} of relevant, "
                f"{kept_irrelevant:4.0%} of irrelevant"
            )


if __name__ == "__main__":
    main()
