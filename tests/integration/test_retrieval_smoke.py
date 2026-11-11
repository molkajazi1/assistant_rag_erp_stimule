"""Integration smoke test: real embedding model + Chroma + BM25 + RRF on a tiny index.

Kept permanently as the "is retrieval fundamentally working" check (DevRoadmap
Phase 4). Records are invented for the test, like the chunking unit tests.
"""

from datetime import date
from decimal import Decimal

import pytest

from erp_rag.corpus.schema import Customer, Invoice, InvoiceStatus, Order, OrderStatus, Product
from erp_rag.indexing.embeddings import Embedder
from erp_rag.ingestion.chunking import record_level_chunk
from erp_rag.retrieval.hybrid_retriever import build_hybrid_index, hybrid_search

RECORDS = [
    Customer(
        id="CUST-0001",
        name="Alice Smith",
        email="alice@example.com",
        address="1 Main St",
        city="Springfield",
        country="Canada",
    ),
    Customer(
        id="CUST-0002",
        name="Bob Jones",
        email="bob@example.com",
        address="2 Oak Ave",
        city="Lakeside",
        country="Norway",
    ),
    Product(
        id="PROD-0001",
        name="Office Chair",
        brand="Comfy Seating",
        category="Furniture",
        unit_price=Decimal("149.00"),
        quantity_in_stock=3,
        reorder_threshold=20,
    ),
    Product(
        id="PROD-0002",
        name="USB-C Hub",
        brand="Portline",
        category="Electronics",
        unit_price=Decimal("39.90"),
        quantity_in_stock=250,
        reorder_threshold=30,
    ),
    Order(
        id="ORD-0001",
        customer_id="CUST-0001",
        order_date=date(2026, 9, 1),
        status=OrderStatus.DELIVERED,
    ),
    Invoice(
        id="INV-0001",
        order_id="ORD-0001",
        invoice_date=date(2026, 9, 2),
        due_date=date(2026, 10, 2),
        amount=Decimal("298.00"),
        status=InvoiceStatus.PAID,
        payment_date=date(2026, 9, 20),
    ),
    Invoice(
        id="INV-0002",
        order_id="ORD-0001",
        invoice_date=date(2026, 9, 3),
        due_date=date(2026, 10, 3),
        amount=Decimal("51.00"),
        status=InvoiceStatus.OVERDUE,
    ),
]


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    return build_hybrid_index(
        record_level_chunk(RECORDS),
        Embedder(),
        collection_name="smoke",
        index_dir=tmp_path_factory.mktemp("chroma"),
    )


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("What is the status of invoice INV-0002?", "INV-0002"),  # exact ID: BM25's job
        ("Which office chairs are running low?", "PROD-0001"),  # meaning: dense's job
        ("Where is Bob Jones located?", "CUST-0002"),
        ("How much does a Portline USB-C hub cost?", "PROD-0002"),
    ],
)
def test_known_query_retrieves_its_known_chunk_first(index, query, expected_id):
    top = hybrid_search(index, query, top_k=3)

    assert top[0].source_ids == [expected_id]


def test_both_indexes_hold_every_chunk(index):
    assert index.dense.count() == len(RECORDS)
    assert len(index.chunks_by_id) == len(RECORDS)


@pytest.mark.parametrize(
    ("query", "expected_id"),
    [
        ("Which client is based in Scandinavia?", "CUST-0002"),  # Norway
        ("something comfortable to sit on at my desk", "PROD-0001"),  # Office Chair
        ("a dongle to connect peripherals to my laptop", "PROD-0002"),  # USB-C Hub
        ("bills that were never settled", "INV-0002"),  # overdue invoice
    ],
)
def test_dense_search_alone_matches_meaning_without_shared_keywords(index, query, expected_id):
    """No query word appears in its target chunk, so only the embedding can find it.

    Not tested on purpose: "running low" vs "3 in stock, reorder threshold 20". The
    embedding reads numbers as text and can't compare them (it ranked an order above
    the low-stock chair), so stock-level questions need structured filtering, not
    semantic search (eval/reports/chunking_benchmark.md).
    """
    assert index.dense.search(query, k=1) == [expected_id]
