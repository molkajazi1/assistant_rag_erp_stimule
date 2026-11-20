"""Unit tests on a tiny invented corpus: boundaries, empty results, ambiguous names."""

import json
from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from erp_rag.agent.tools import TOOLS, ErpStore, call_tool, tool_specs
from erp_rag.agent.tools.aggregations import count_orders, sum_invoices, units_sold
from erp_rag.agent.tools.filters import (
    filter_invoices,
    filter_orders,
    filter_products,
    upcoming_due_invoices,
)
from erp_rag.agent.tools.joins import (
    invoice_for_order,
    latest_order,
    order_lines,
    product_buyers,
    trace_invoice,
)
from erp_rag.agent.tools.resolve import find_customers, find_products, get_records
from erp_rag.corpus.schema import (
    Customer,
    Invoice,
    InvoiceStatus,
    Order,
    OrderLineItem,
    OrderStatus,
    Product,
)

AS_OF = date(2026, 10, 22)


def customer(id_: str, name: str) -> Customer:
    return Customer(
        id=id_, name=name, email="x@example.com", address="1 Main St", city="Town", country="Chad"
    )


def product(id_, name, brand, category="Electronics", price="10.00", stock=50, threshold=10):
    return Product(
        id=id_,
        name=name,
        brand=brand,
        category=category,
        unit_price=Decimal(price),
        quantity_in_stock=stock,
        reorder_threshold=threshold,
    )


def order(id_, customer_id, day, status=OrderStatus.DELIVERED):
    return Order(id=id_, customer_id=customer_id, order_date=day, status=status)


def line(id_, order_id, product_id, quantity):
    return OrderLineItem(
        id=id_, order_id=order_id, product_id=product_id, quantity=quantity, unit_price="10.00"
    )


def invoice(id_, order_id, amount, due, status=InvoiceStatus.PENDING, paid_on=None):
    return Invoice(
        id=id_,
        order_id=order_id,
        invoice_date=date(2026, 9, 1),
        due_date=due,
        amount=Decimal(amount),
        status=status,
        payment_date=paid_on,
    )


@pytest.fixture
def store() -> ErpStore:
    return ErpStore.from_records(
        [
            customer("CUST-0001", "Danielle Lee"),
            customer("CUST-0002", "Charles Lee"),
            customer("CUST-0003", "Leeann Park"),
            customer("CUST-0004", "Mr. Mark Lloyd"),
            product("PROD-0001", "Aluminum Rod", "Hancock and Sons", "Raw Materials", "20.00"),
            product("PROD-0002", "Aluminum Rod", "Bryant Group", "Raw Materials", stock=3),
            product("PROD-0003", "Sticky Notes", "Warner, Carr and Archer", "Office Supplies"),
            product("PROD-0004", "Webcam", "Smith-Thomas", price="450.00", stock=10),
            order("ORD-0001", "CUST-0001", date(2026, 9, 1)),
            order("ORD-0002", "CUST-0001", date(2026, 10, 1), OrderStatus.CANCELLED),
            order("ORD-0003", "CUST-0002", date(2026, 10, 20), OrderStatus.SHIPPED),
            order("ORD-0004", "CUST-0002", date(2026, 10, 25), OrderStatus.PENDING),
            line("OLI-0001", "ORD-0001", "PROD-0003", 5),
            line("OLI-0002", "ORD-0002", "PROD-0003", 7),
            line("OLI-0003", "ORD-0003", "PROD-0003", 2),
            line("OLI-0004", "ORD-0003", "PROD-0001", 1),
            invoice(
                "INV-0001",
                "ORD-0001",
                "100.00",
                date(2026, 9, 30),
                InvoiceStatus.PAID,
                date(2026, 9, 30),
            ),
            invoice("INV-0002", "ORD-0003", "250.50", AS_OF),
            invoice("INV-0003", "ORD-0003", "40.00", date(2026, 10, 1), InvoiceStatus.OVERDUE),
        ]
    )


def ids(result) -> list[str]:
    return [r.id for r in result.records]


# --- Lookups and name resolution ------------------------------------------------------


def test_get_records_finds_any_table_and_skips_unknown_ids(store):
    assert ids(get_records(store, ["inv-0002", "CUST-0003", "NOPE-1"])) == [
        "INV-0002",
        "CUST-0003",
    ]


def test_ambiguous_customer_name_returns_every_candidate_as_whole_words(store):
    assert ids(find_customers(store, "Lee")) == ["CUST-0001", "CUST-0002"]


def test_full_and_partial_customer_names_resolve(store):
    assert ids(find_customers(store, "charles lee")) == ["CUST-0002"]
    assert ids(find_customers(store, "Mark Lloyd")) == ["CUST-0004"]
    assert ids(find_customers(store, "Leean")) == ["CUST-0003"]  # prefix fallback


def test_unknown_or_empty_name_returns_nothing(store):
    assert find_customers(store, "Zebedee").count == 0
    assert find_customers(store, "  ").count == 0
    assert find_products(store, "the by of").count == 0


def test_product_search_matches_name_and_brand_words_with_plurals(store):
    assert ids(find_products(store, "aluminum rods")) == ["PROD-0001", "PROD-0002"]
    assert ids(find_products(store, "Hancock and Sons aluminum rod")) == ["PROD-0001"]
    assert ids(find_products(store, "sticky notes by Warner")) == ["PROD-0003"]


# --- Filters -------------------------------------------------------------------------


def test_low_stock_is_strictly_below_threshold(store):
    # PROD-0004 has stock equal to its threshold (10): not low.
    assert ids(filter_products(store, low_stock=True)) == ["PROD-0002"]


def test_price_bounds_are_inclusive_and_category_ignores_case(store):
    result = filter_products(store, category="electronics", min_price=Decimal(450))
    assert ids(result) == ["PROD-0004"]
    assert filter_products(store, max_price=Decimal("9.99")).count == 0


def test_filter_orders_by_status_and_date_bounds_with_customers(store):
    result = filter_orders(store, date_from=date(2026, 10, 1), date_to=date(2026, 10, 20))
    assert ids(result) == ["ORD-0002", "ORD-0003"]
    assert result.source_ids == ["ORD-0002", "ORD-0003", "CUST-0001", "CUST-0002"]
    assert ids(filter_orders(store, status="shipped")) == ["ORD-0003"]


def test_filter_invoices_by_customer_cites_the_orders_it_went_through(store):
    result = filter_invoices(store, customer_id="CUST-0002")
    assert ids(result) == ["INV-0002", "INV-0003"]
    assert result.source_ids == ["INV-0002", "INV-0003", "ORD-0003"]
    assert filter_invoices(store, status="paid").source_ids == ["INV-0001"]


def test_filter_invoices_by_payment_range_skips_unpaid(store):
    paid = filter_invoices(store, paid_from=date(2026, 9, 30), paid_to=date(2026, 9, 30))
    assert ids(paid) == ["INV-0001"]
    assert ids(filter_invoices(store, paid=False)) == ["INV-0002", "INV-0003"]


def test_upcoming_due_includes_today_and_excludes_overdue_and_paid(store):
    assert ids(upcoming_due_invoices(store, until=date(2026, 10, 31), as_of=AS_OF)) == ["INV-0002"]
    assert upcoming_due_invoices(store, until=AS_OF, as_of=date(2026, 10, 23)).count == 0


# --- Aggregations ----------------------------------------------------------------------


def test_count_orders_breaks_down_by_status(store):
    result = count_orders(store, customer_id="CUST-0001")
    assert result.count == 2
    assert result.counts_by_status == {"cancelled": 1, "delivered": 1}


def test_sum_invoices_totals_amounts_and_empty_sum_is_zero(store):
    assert sum_invoices(store, customer_id="CUST-0002").total == Decimal("290.50")
    empty = sum_invoices(store, customer_id="CUST-0003")
    assert (empty.count, empty.total, empty.source_ids) == (0, Decimal(0), [])


def test_units_sold_excludes_cancelled_orders_unless_asked(store):
    sold = units_sold(store, "PROD-0003")
    assert (sold.total, ids(sold)) == (7, ["OLI-0001", "OLI-0003"])
    assert units_sold(store, "PROD-0003", include_cancelled=True).total == 14
    assert units_sold(store, "PROD-9999").source_ids == []


# --- Joins -----------------------------------------------------------------------------


def test_latest_order_ignores_orders_after_as_of(store):
    assert ids(latest_order(store, "CUST-0002", as_of=AS_OF)) == ["ORD-0003"]
    assert ids(latest_order(store, "CUST-0002", as_of=date(2026, 10, 25))) == ["ORD-0004"]
    assert latest_order(store, "CUST-0003").count == 0


def test_order_lines_bring_their_products(store):
    result = order_lines(store, "ORD-0003")
    assert result.source_ids == ["OLI-0003", "OLI-0004", "ORD-0003", "PROD-0003", "PROD-0001"]
    assert order_lines(store, "ORD-9999").count == 0


def test_invoice_for_order_and_trace_invoice_walk_the_chain(store):
    assert ids(invoice_for_order(store, "ORD-0004")) == []
    assert trace_invoice(store, "INV-0001").source_ids == ["INV-0001", "ORD-0001", "CUST-0001"]
    assert trace_invoice(store, "INV-9999").count == 0


def test_product_buyers_are_unique_customers_of_non_cancelled_orders(store):
    result = product_buyers(store, "PROD-0003")
    assert ids(result) == ["CUST-0001", "CUST-0002"]
    assert "ORD-0002" not in result.source_ids


# --- Registry --------------------------------------------------------------------------


def test_every_tool_has_a_spec_with_a_one_line_description_and_no_store():
    specs = tool_specs()
    assert [s["name"] for s in specs] == list(TOOLS)
    for spec in specs:
        assert spec["description"] and "\n" not in spec["description"]
        assert "store" not in spec["input_schema"].get("properties", {})


def test_call_tool_validates_arguments_and_returns_json(store):
    result = call_tool("sum_invoices", {"customer_id": "CUST-0002", "due_to": "2026-10-22"}, store)
    json.dumps(result)  # plain JSON all the way down
    assert result["total"] == "290.50"
    assert result["source_ids"] == ["INV-0002", "INV-0003", "ORD-0003"]


def test_call_tool_rejects_bad_arguments_and_unknown_tools(store):
    with pytest.raises(ValidationError):
        call_tool("filter_orders", {"status": "lost"}, store)
    with pytest.raises(ValidationError):
        call_tool("filter_orders", {"colour": "red"}, store)
    with pytest.raises(KeyError):
        call_tool("delete_everything", {}, store)
