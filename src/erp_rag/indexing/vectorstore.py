"""Dense vector index: a Chroma collection, embedded or on a Chroma server.

Two modes, one class:
- Server (the Docker stack): when CHROMA_HOST is set, the store talks over HTTP
  to the `chroma` service from docker-compose.yml, its own container.
- Embedded: an explicit `path`, or no CHROMA_HOST, keeps Chroma in-process and
  on disk. Tests always pass a temporary path, so they never touch the shared
  server and still run in CI without docker compose.

A class because it holds a persistent Chroma client connection between calls
(DevRoadmap.md code-style note). Embeddings are computed by our own Embedder and
passed in explicitly, so Chroma's default embedding model is never downloaded or
used behind our back.
"""

import os
from pathlib import Path

import chromadb
from chromadb.config import Settings

from erp_rag.indexing.embeddings import Embedder

DEFAULT_INDEX_DIR = Path(__file__).resolve().parents[3] / "data" / "processed" / "chroma"
_BATCH_SIZE = 256

# HNSW is an approximate search. With Chroma's defaults (low search depth, multi-threaded
# build), 2 of the 20 golden questions got a different dense ranking on every rebuild,
# so benchmark numbers moved between identical runs. A deep search and a single-threaded
# build make it exact and reproducible: 20/20 rankings identical across rebuilds and
# equal to brute-force cosine search. Cheap at this corpus size (~1,400 chunks).
_HNSW_SETTINGS = {
    "hnsw:space": "cosine",
    "hnsw:search_ef": 500,
    "hnsw:construction_ef": 500,
    "hnsw:num_threads": 1,
}


def chroma_client(path: Path | None = None):
    """Embedded client for an explicit path, else the server named by CHROMA_HOST,
    else embedded under data/processed/chroma/."""
    settings = Settings(anonymized_telemetry=False)
    host = os.environ.get("CHROMA_HOST")
    if path is None and host:
        port = int(os.environ.get("CHROMA_PORT", "8000"))
        return chromadb.HttpClient(host=host, port=port, settings=settings)
    return chromadb.PersistentClient(path=str(path or DEFAULT_INDEX_DIR), settings=settings)


class ChromaStore:
    def __init__(self, collection_name: str, embedder: Embedder, path: Path | None = None):
        self._embedder = embedder
        self._client = chroma_client(path)
        self._collection_name = collection_name
        self._collection = self._open_collection()

    def rebuild(self, chunk_ids: list[str], texts: list[str], metadatas: list[dict]) -> None:
        """Replace the collection's content entirely, so every benchmark run indexes
        exactly the given chunks and nothing left over from a previous run."""
        self._client.delete_collection(self._collection_name)
        self._collection = self._open_collection()
        for start in range(0, len(chunk_ids), _BATCH_SIZE):
            end = start + _BATCH_SIZE
            self._collection.add(
                ids=chunk_ids[start:end],
                documents=texts[start:end],
                embeddings=self._embedder.embed_documents(texts[start:end]),
                metadatas=metadatas[start:end],
            )

    def search(self, query: str, k: int) -> list[str]:
        """Top-k chunk IDs by cosine similarity to the query."""
        k = min(k, self._collection.count())
        if k == 0:
            return []
        result = self._collection.query(
            query_embeddings=[self._embedder.embed_query(query)], n_results=k
        )
        return result["ids"][0]

    def count(self) -> int:
        return self._collection.count()

    def _open_collection(self):
        return self._client.get_or_create_collection(
            name=self._collection_name, metadata=_HNSW_SETTINGS
        )
