"""Filters: conditions on numbers, dates and statuses, which retrieval can't evaluate.

See eval/reports/chunking_benchmark.md finding 4: to an embedding, "3 in stock,
threshold 20" and "250 in stock, threshold 30" look alike. These tools compare
the typed fields instead. Every bound is inclusive; a None bound is no bound.
"""

from datetime import date
from decimal import Decimal

from erp_rag.agent.tools.result import ToolResult, matched
from erp_rag.agent.tools.store import ErpStore
from erp_rag.corpus.schema import (
    CORPUS_REFERENCE_DATE,
    Invoice,
    InvoiceStatus,
    Order,
    OrderStatus,
    Product,
)


def filter_products(
    store: ErpStore,
    low_stock: bool = False,
    category: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
) -> ToolResult:
    """Products by low stock (below reorder threshold), category and unit price range."""
    return matched(select_products(store, low_stock, category, min_price, max_price))


def filter_orders(
    store: ErpStore,
    status: OrderStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: str | None = None,
) -> ToolResult:
    """Orders by status, order date range and customer, with each order's customer."""
    orders = select_orders(store, status, date_from, date_to, customer_id)
    return matched(orders, related=customers_of(store, orders))


def filter_invoices(
    store: ErpStore,
    status: InvoiceStatus | None = None,
    paid: bool | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    paid_from: date | None = None,
    paid_to: date | None = None,
    customer_id: str | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
) -> ToolResult:
    """Invoices by status, paid or not, due/payment date range, customer and amount range."""
    invoices = select_invoices(
        store,
        status,
        paid,
        due_from,
        due_to,
        paid_from,
        paid_to,
        customer_id,
        min_amount,
        max_amount,
    )
    return matched(invoices, related=orders_through(store, invoices, customer_id))


def upcoming_due_invoices(
    store: ErpStore, until: date, as_of: date = CORPUS_REFERENCE_DATE
) -> ToolResult:
    """Unpaid invoices falling due between today (as_of) and `until`, both included."""
    invoices = select_invoices(store, paid=False, due_from=as_of, due_to=until)
    return matched(invoices)


# --- Selection helpers, shared with the aggregation tools ---------------------------


def select_products(
    store: ErpStore,
    low_stock: bool = False,
    category: str | None = None,
    min_price: Decimal | None = None,
    max_price: Decimal | None = None,
) -> list[Product]:
    return [
        p
        for p in store.products.values()
        if (not low_stock or p.quantity_in_stock < p.reorder_threshold)
        and (category is None or p.category.casefold() == category.casefold())
        and _within(p.unit_price, min_price, max_price)
    ]


def select_orders(
    store: ErpStore,
    status: OrderStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: str | None = None,
) -> list[Order]:
    return [
        o
        for o in store.orders.values()
        if (status is None or o.status == status)
        and _within(o.order_date, date_from, date_to)
        and (customer_id is None or o.customer_id == customer_id)
    ]


def select_invoices(
    store: ErpStore,
    status: InvoiceStatus | None = None,
    paid: bool | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    paid_from: date | None = None,
    paid_to: date | None = None,
    customer_id: str | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
) -> list[Invoice]:
    payment_range = paid_from is not None or paid_to is not None
    return [
        i
        for i in store.invoices.values()
        if (status is None or i.status == status)
        and (paid is None or (i.payment_date is not None) == paid)
        and _within(i.due_date, due_from, due_to)
        and (not payment_range or (i.payment_date and _within(i.payment_date, paid_from, paid_to)))
        and (customer_id is None or store.orders[i.order_id].customer_id == customer_id)
        and _within(i.amount, min_amount, max_amount)
    ]


def customers_of(store: ErpStore, orders: list[Order]) -> list:
    return [store.customers[o.customer_id] for o in orders]


def orders_through(store: ErpStore, invoices: list[Invoice], customer_id: str | None) -> list:
    # A customer filter walks invoice -> order -> customer, so those orders are cited too.
    return [store.orders[i.order_id] for i in invoices] if customer_id else []


def _within(value, low, high) -> bool:
    return (low is None or value >= low) and (high is None or value <= high)
