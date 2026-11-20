"""Retrieval metrics computed from the golden dataset's expected source IDs.

Exact and free: no LLM judge involved (RAGAS, which needs one, comes in Phase 9).
A retrieved chunk counts as relevant if it contains at least one expected record;
the records it covers are its source_ids.

Two precisions, because they answer different questions:
- chunk_precision: share of retrieved chunks containing at least one expected
  record. A 40-record chunk with 1 useful record counts as fully relevant, so this
  one hides waste inside big chunks.
- record_precision: share of the records handed to the generator that were
  actually needed. This is the one that measures wasted context.
"""

from dataclasses import dataclass

from erp_rag.ingestion.chunking import Chunk


@dataclass(frozen=True)
class RetrievalScores:
    recall: float  # share of expected records covered by the top-k chunks
    hit: float  # 1 if any expected record is in the top-k, else 0
    reciprocal_rank: float  # 1 / rank of the first relevant chunk, 0 if none
    chunk_precision: float  # share of retrieved chunks containing an expected record
    record_precision: float  # share of retrieved records that are expected (waste measure)
    context_words: int  # words handed to the generator: the cost side of recall


def score_retrieval(retrieved: list[Chunk], expected_ids: set[str]) -> RetrievalScores:
    relevant = [bool(expected_ids & set(chunk.source_ids)) for chunk in retrieved]
    retrieved_records = {source for chunk in retrieved for source in chunk.source_ids}
    covered = expected_ids & retrieved_records
    first_relevant = next((rank for rank, hit in enumerate(relevant, start=1) if hit), None)
    return RetrievalScores(
        recall=len(covered) / len(expected_ids),
        hit=float(any(relevant)),
        reciprocal_rank=1 / first_relevant if first_relevant else 0.0,
        chunk_precision=sum(relevant) / len(retrieved) if retrieved else 0.0,
        record_precision=len(covered) / len(retrieved_records) if retrieved_records else 0.0,
        context_words=sum(len(chunk.text.split()) for chunk in retrieved),
    )


def take_word_budget(ranked: list[Chunk], budget: int) -> list[Chunk]:
    """The best-ranked chunks that fit in `budget` words, in rank order.

    Comparing strategies at the same k is unfair when chunk sizes differ (10 fixed-size
    chunks are ~2,000 words, 10 record chunks ~150). Cutting every strategy's ranking
    at the same word budget compares them on what the generator would actually read.
    Stops at the first chunk that doesn't fit, so the rank order is never skipped over.
    """
    taken: list[Chunk] = []
    used = 0
    for chunk in ranked:
        words = len(chunk.text.split())
        if used + words > budget:
            break
        taken.append(chunk)
        used += words
    return taken


def mean_scores(scores: list[RetrievalScores]) -> dict[str, float]:
    fields = (
        "recall",
        "hit",
        "reciprocal_rank",
        "chunk_precision",
        "record_precision",
        "context_words",
    )
    return {name: sum(getattr(s, name) for s in scores) / len(scores) for name in fields}
