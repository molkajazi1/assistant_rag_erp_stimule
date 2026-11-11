"""Stable chunk IDs shared by the dense and sparse indexes.

Where each chunk has its own primary record (record-level and hierarchical), the
chunk ID is that record's ID, so a changed record maps to exactly one chunk that
can be updated in place (ARCHITECTURE.md §4b). Fixed-size chunks span many
records, so they fall back to a position-based ID.
"""

from erp_rag.ingestion.chunking import Chunk


def assign_chunk_ids(chunks: list[Chunk]) -> list[str]:
    primary_ids = [chunk.source_ids[0] for chunk in chunks]
    if len(set(primary_ids)) == len(primary_ids):
        return primary_ids
    return [f"{chunk.strategy}-{position:05d}" for position, chunk in enumerate(chunks)]
