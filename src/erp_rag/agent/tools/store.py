"""The typed corpus, indexed once so every tool is a cheap lookup.

ErpStore is the one class in the tools package: it holds real state (the five
tables keyed by ID, plus the join indexes the multi-hop tools walk). Tools are
plain functions that take a store as their first argument.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from erp_rag.corpus.schema import Customer, Invoice, Order, OrderLineItem, Product
from erp_rag.ingestion.chunking import Record
from erp_rag.ingestion.loaders import DEFAULT_DATA_DIR, load_records


@dataclass
class ErpStore:
    customers: dict[str, Customer] = field(default_factory=dict)
    products: dict[str, Product] = field(default_factory=dict)
    orders: dict[str, Order] = field(default_factory=dict)
    line_items: dict[str, OrderLineItem] = field(default_factory=dict)
    invoices: dict[str, Invoice] = field(default_factory=dict)
    # Join indexes: parent ID to the child IDs that reference it.
    orders_by_customer: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    lines_by_order: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    lines_by_product: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    invoices_by_order: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    @classmethod
    def from_records(cls, records: list[Record]) -> "ErpStore":
        store = cls()
        for record in records:
            match record:
                case Customer():
                    store.customers[record.id] = record
                case Product():
                    store.products[record.id] = record
                case Order():
                    store.orders[record.id] = record
                    store.orders_by_customer[record.customer_id].append(record.id)
                case OrderLineItem():
                    store.line_items[record.id] = record
                    store.lines_by_order[record.order_id].append(record.id)
                    store.lines_by_product[record.product_id].append(record.id)
                case Invoice():
                    store.invoices[record.id] = record
                    store.invoices_by_order[record.order_id].append(record.id)
        return store

    def get(self, record_id: str) -> Record | None:
        """Any record by ID, whatever its table."""
        for table in (self.customers, self.products, self.orders, self.line_items, self.invoices):
            if record_id in table:
                return table[record_id]
        return None


@cache
def default_store(data_dir: Path = DEFAULT_DATA_DIR) -> ErpStore:
    """The committed corpus in data/raw/, loaded and indexed on first use."""
    return ErpStore.from_records(load_records(data_dir))
