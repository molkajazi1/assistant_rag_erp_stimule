"""Build the hybrid (Chroma + BM25) index for one chunking strategy, or all of them.

    docker compose run --rm backend python scripts/build_index.py      # every strategy
    docker compose run --rm backend python scripts/build_index.py --strategy hierarchical

The strategy is chosen by name (CHUNKING_STRATEGIES), so the same command serves
every ablation. In the Docker stack, collections live in the `chroma` service.
"""

import argparse
import time

from erp_rag.indexing.embeddings import DEFAULT_EMBEDDING_MODEL, Embedder
from erp_rag.ingestion.chunking import CHUNKING_STRATEGIES
from erp_rag.ingestion.loaders import load_chunks
from erp_rag.retrieval.hybrid_retriever import build_hybrid_index


def collection_name(strategy: str) -> str:
    return f"chunks_{strategy}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--strategy", choices=list(CHUNKING_STRATEGIES), action="append")
    parser.add_argument("--model", default=DEFAULT_EMBEDDING_MODEL)
    args = parser.parse_args()

    embedder = Embedder(args.model)
    for strategy in args.strategy or list(CHUNKING_STRATEGIES):
        started = time.perf_counter()
        chunks = load_chunks(strategy)
        build_hybrid_index(chunks, embedder, collection_name(strategy))
        print(
            f"{strategy}: {len(chunks)} chunks indexed with {args.model} "
            f"in {time.perf_counter() - started:.1f}s"
        )


if __name__ == "__main__":
    main()
