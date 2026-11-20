"""Aggregations: counts and sums over filtered records.

See eval/reports/chunking_benchmark.md finding 5: q015 needs 43 invoices, more
than any top k retrieves. These tools filter with the same rules as filters.py,
then count or sum, and still return every record they counted so it can be cited.
"""

from collections import Counter
from datetime import date
from decimal import Decimal

from erp_rag.agent.tools.filters import (
    customers_of,
    orders_through,
    select_invoices,
    select_orders,
)
from erp_rag.agent.tools.result import ToolResult, matched
from erp_rag.agent.tools.store import ErpStore
from erp_rag.corpus.schema import InvoiceStatus, OrderStatus


def count_orders(
    store: ErpStore,
    status: OrderStatus | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    customer_id: str | None = None,
) -> ToolResult:
    """Count orders matching the filters, with a breakdown per status (e.g. how many cancelled)."""
    orders = select_orders(store, status, date_from, date_to, customer_id)
    return matched(
        orders,
        related=customers_of(store, orders),
        counts_by_status=_by_status(o.status for o in orders),
    )


def sum_invoices(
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
    """Total amount and count of invoices matching the filters (e.g. a customer's overdue debt)."""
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
    return matched(
        invoices,
        related=orders_through(store, invoices, customer_id),
        total=sum((i.amount for i in invoices), Decimal(0)),
        counts_by_status=_by_status(i.status for i in invoices),
    )


def units_sold(store: ErpStore, product_id: str, include_cancelled: bool = False) -> ToolResult:
    """Units of a product sold, over its order lines (cancelled orders excluded by default)."""
    lines = sold_lines(store, product_id, include_cancelled)
    product = [store.products[product_id]] if product_id in store.products else []
    return matched(
        lines,
        related=[*product, *(store.orders[li.order_id] for li in lines)],
        total=sum(li.quantity for li in lines),
    )


def sold_lines(store: ErpStore, product_id: str, include_cancelled: bool = False) -> list:
    lines = [store.line_items[i] for i in store.lines_by_product.get(product_id, [])]
    if include_cancelled:
        return lines
    return [li for li in lines if store.orders[li.order_id].status != OrderStatus.CANCELLED]


def _by_status(statuses) -> dict[str, int]:
    return dict(sorted(Counter(s.value for s in statuses).items()))
