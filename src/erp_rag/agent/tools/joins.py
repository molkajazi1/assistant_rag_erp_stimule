"""Joins for multi-hop questions: follow the foreign keys between tables.

invoice -> order -> customer, order -> line items -> products, a customer's
latest order, and a product's buyers. Unknown IDs give an empty result, not an
error, so the agent can tell the user nothing matched.
"""

from datetime import date

from erp_rag.agent.tools.aggregations import sold_lines
from erp_rag.agent.tools.result import ToolResult, matched
from erp_rag.agent.tools.store import ErpStore
from erp_rag.corpus.schema import CORPUS_REFERENCE_DATE


def latest_order(
    store: ErpStore, customer_id: str, as_of: date = CORPUS_REFERENCE_DATE
) -> ToolResult:
    """A customer's most recent order placed on or before today (as_of)."""
    orders = [
        store.orders[i]
        for i in store.orders_by_customer.get(customer_id, [])
        if store.orders[i].order_date <= as_of
    ]
    if not orders:
        return matched([])
    latest = max(orders, key=lambda o: (o.order_date, o.id))
    return matched([latest], related=[store.customers[customer_id]])


def order_lines(store: ErpStore, order_id: str) -> ToolResult:
    """The line items of an order, with the order and each line's product."""
    if order_id not in store.orders:
        return matched([])
    lines = [store.line_items[i] for i in store.lines_by_order.get(order_id, [])]
    products = [store.products[li.product_id] for li in lines]
    return matched(lines, related=[store.orders[order_id], *products])


def invoice_for_order(store: ErpStore, order_id: str) -> ToolResult:
    """The invoice of an order (none if the order isn't shipped or delivered yet)."""
    if order_id not in store.orders:
        return matched([])
    invoices = [store.invoices[i] for i in store.invoices_by_order.get(order_id, [])]
    return matched(invoices, related=[store.orders[order_id]])


def trace_invoice(store: ErpStore, invoice_id: str) -> ToolResult:
    """An invoice with the order it bills and the customer who placed that order."""
    invoice = store.invoices.get(invoice_id)
    if invoice is None:
        return matched([])
    order = store.orders[invoice.order_id]
    return matched([invoice], related=[order, store.customers[order.customer_id]])


def product_buyers(store: ErpStore, product_id: str, include_cancelled: bool = False) -> ToolResult:
    """Customers who bought a product, with the order lines and orders that prove it."""
    lines = sold_lines(store, product_id, include_cancelled)
    orders = [store.orders[li.order_id] for li in lines]
    buyers = [store.customers[o.customer_id] for o in orders]
    product = [store.products[product_id]] if product_id in store.products else []
    return matched(
        sorted({c.id: c for c in buyers}.values(), key=lambda c: c.id),
        related=[*product, *lines, *orders],
    )
