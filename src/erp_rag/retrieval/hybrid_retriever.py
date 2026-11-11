"""Hybrid retrieval: dense (Chroma) + sparse (BM25), fused with Reciprocal Rank Fusion.

Dense search matches meaning ("a client in Scandinavia" ~ "Norway"); BM25 matches
exact rare terms ("INV-0057"). Neither compares numbers: "running low" vs "4 in stock,
threshold 47" is a filter over structured fields, not a retrieval problem. RRF merges the two rankings by position
only, since their raw scores (cosine vs BM25) aren't on a comparable scale.
"""

from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from erp_rag.indexing.chunk_ids import assign_chunk_ids
from erp_rag.indexing.embeddings import Embedder
from erp_rag.indexing.sparse_index import BM25Index
from erp_rag.indexing.vectorstore import ChromaStore
from erp_rag.ingestion.chunking import Chunk

RRF_K = 60  # standard constant from the original RRF paper; damps the weight of top ranks
DEFAULT_TOP_K = 10
CANDIDATES_PER_RETRIEVER = 50  # how deep each retriever's list goes before fusion


def rrf_fuse(rankings: list[list[str]], k: int = RRF_K) -> list[tuple[str, float]]:
    """Fuse ranked ID lists: each ID scores sum(1 / (k + rank)) over the lists it
    appears in. Ties break by ID so the output is deterministic."""
    scores: dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for rank, item_id in enumerate(ranking, start=1):
            scores[item_id] += 1 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


@dataclass
class HybridIndex:
    dense: ChromaStore
    sparse: BM25Index
    chunks_by_id: dict[str, Chunk]


def build_hybrid_index(
    chunks: list[Chunk],
    embedder: Embedder,
    collection_name: str,
    index_dir: Path | None = None,
) -> HybridIndex:
    """Index the same chunks, under the same IDs, in both retrievers. `index_dir`
    forces an embedded Chroma there; None uses the server if CHROMA_HOST is set."""
    chunk_ids = assign_chunk_ids(chunks)
    texts = [chunk.text for chunk in chunks]
    metadatas = [
        {"strategy": chunk.strategy, "source_ids": ",".join(chunk.source_ids)} for chunk in chunks
    ]
    dense = ChromaStore(collection_name, embedder, index_dir)
    dense.rebuild(chunk_ids, texts, metadatas)
    return HybridIndex(
        dense=dense,
        sparse=BM25Index(chunk_ids, texts),
        chunks_by_id=dict(zip(chunk_ids, chunks, strict=True)),
    )


def hybrid_search(
    index: HybridIndex,
    query: str,
    top_k: int = DEFAULT_TOP_K,
    candidates: int = CANDIDATES_PER_RETRIEVER,
) -> list[Chunk]:
    """Top-k chunks for the query, best first."""
    fused = rrf_fuse(
        [index.dense.search(query, candidates), index.sparse.search(query, candidates)]
    )
    return [index.chunks_by_id[chunk_id] for chunk_id, _ in fused[:top_k]]
