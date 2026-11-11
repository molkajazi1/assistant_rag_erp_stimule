from erp_rag.indexing.chunk_ids import assign_chunk_ids
from erp_rag.ingestion.chunking import Chunk


def test_record_chunks_use_their_record_id():
    """Stable IDs: a changed record maps to exactly one chunk (ARCHITECTURE.md §4b)."""
    chunks = [
        Chunk(text="a", source_ids=["CUST-0001"], strategy="record_level"),
        Chunk(text="b", source_ids=["OLI-0001", "ORD-0001"], strategy="hierarchical"),
    ]

    assert assign_chunk_ids(chunks) == ["CUST-0001", "OLI-0001"]


def test_chunks_spanning_shared_records_get_unique_positional_ids():
    chunks = [
        Chunk(text="a", source_ids=["CUST-0001", "CUST-0002"], strategy="fixed_size"),
        Chunk(text="b", source_ids=["CUST-0001"], strategy="fixed_size"),
    ]

    assert assign_chunk_ids(chunks) == ["fixed_size-00000", "fixed_size-00001"]
