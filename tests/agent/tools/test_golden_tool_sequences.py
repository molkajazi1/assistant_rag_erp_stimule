"""Golden equivalence: every golden question is answerable by tool calls alone.

For each entry, a short tool sequence (the design input for the agent, track D)
reaches the answer; it must cite exactly the records the truth verifiers in
tests/eval/test_golden_answers.py derive, and its counts and totals must be facts
those verifiers require. The verifiers are imported, never copied or edited.
"""

import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from erp_rag.agent.tools import TOOLS, default_store
from erp_rag.agent.tools.result import ToolResult

VERIFIERS_PATH = Path(__file__).resolve().parents[2] / "eval" / "test_golden_answers.py"


def _load_verifiers():
    # tests/ isn't a package, so the module is loaded from its path under its own name.
    spec = importlib.util.spec_from_file_location("golden_verifiers", VERIFIERS_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


golden = _load_verifiers()


@pytest.fixture(scope="module")
def corpus():
    """The verifiers' own view of the corpus, built the way their fixture builds it."""
    c = golden.Corpus()
    store = default_store()
    c.customers, c.products, c.orders, c.invoices = (
        store.customers,
        store.products,
        store.orders,
        store.invoices,
    )
    c.line_items = list(store.line_items.values())
    return c


def call(tool: str, /, **arguments) -> ToolResult:
    return TOOLS[tool](default_store(), **arguments)


def one_id(result: ToolResult) -> str:
    assert result.count == 1, f"expected one match, got {[r.id for r in result.records]}"
    return result.records[0].id


def money(amount: Decimal) -> str:
    return f"${amount:,.2f}"


class Trace:
    """Collects the source IDs of every tool call in one question's sequence."""

    def __init__(self):
        self.source_ids: set[str] = set()

    def __call__(self, tool: str, /, **arguments) -> ToolResult:
        result = call(tool, **arguments)
        self.source_ids |= set(result.source_ids)
        return result


# Each sequence returns (source IDs it cites, facts it states). The facts must be
# among the ones the verifier says the golden answer contains.
Answered = tuple[set[str], list[str]]


def q001() -> Answered:
    t = Trace()
    invoice = t("get_records", ids=["INV-0057"]).records[0]
    return t.source_ids, [invoice.id, str(invoice.due_date), invoice.status.value]


def q002() -> Answered:
    t = Trace()
    p = t("find_products", query="Warner sticky notes").records
    assert len(p) == 1
    return t.source_ids, [f"{p[0].quantity_in_stock} units left"]


def q003() -> Answered:
    t = Trace()
    customer = t("find_customers", name="Elizabeth Riggs").records
    assert len(customer) == 1
    return t.source_ids, [customer[0].email]


def q004() -> Answered:
    t = Trace()
    rods = t("find_products", query="aluminum rods")
    return t.source_ids, [f"{rods.count} different products called Aluminum Rod"]


def q005() -> Answered:
    t = Trace()
    p = t("find_products", query="Adams-Clark mechanical keyboard").records
    assert len(p) == 1
    return t.source_ids, [p[0].id, money(p[0].unit_price)]


def q006() -> Answered:
    t = Trace()
    low = t("filter_products", low_stock=True)
    return t.source_ids, [f"{low.count} products"]


def q007() -> Answered:
    t = Trace()
    shipped = t("filter_orders", status="shipped")
    return t.source_ids, [f"{shipped.count} orders"]


def q008() -> Answered:
    t = Trace()
    due = t("upcoming_due_invoices", until=date(2026, 10, 31))
    facts = [f"{i.id} ({money(i.amount)}, due {i.due_date})" for i in due.records]
    return t.source_ids, [f"{due.count} unpaid invoices", *facts]


def q009() -> Answered:
    t = Trace()
    pricey = t("filter_products", category="Electronics", min_price=Decimal(450))
    return t.source_ids, [f"{pricey.count} Electronics products"]


def q010() -> Answered:
    t = Trace()
    cancelled = t("filter_orders", status="cancelled", date_from=date(2026, 9, 1))
    return t.source_ids, [f"{cancelled.count} orders"]


def q011() -> Answered:
    t = Trace()
    customer_id = one_id(t("find_customers", name="Elizabeth Riggs"))
    orders = t("count_orders", customer_id=customer_id)
    cancelled = orders.counts_by_status.get("cancelled", 0)
    return t.source_ids, [f"{orders.count} orders", f"{cancelled} of which were cancelled"]


def _overdue_debt(t: Trace, name: str) -> list[str]:
    customer_id = one_id(t("find_customers", name=name))
    debt = t("sum_invoices", customer_id=customer_id, status="overdue")
    return [f"{debt.count} overdue invoices", money(debt.total)]


def q012() -> Answered:
    t = Trace()
    return t.source_ids, _overdue_debt(t, "Jeffrey Cox")


def q013() -> Answered:
    t = Trace()
    lees = t("find_customers", name="Lee")
    assert lees.count > 1, "the agent must clarify, not pick one"
    return t.source_ids, ["customers are named Lee"]


def q014() -> Answered:
    t = Trace()
    product_id = one_id(t("find_products", query="Warner sticky notes"))
    sold = t("units_sold", product_id=product_id)
    return t.source_ids, [f"{sold.total} units", f"{sold.count} order lines"]


def q015() -> Answered:
    t = Trace()
    q3 = t("sum_invoices", paid_from=date(2026, 7, 1), paid_to=date(2026, 9, 30))
    return t.source_ids, [money(q3.total), f"{q3.count} invoices"]


def q016() -> Answered:
    t = Trace()
    customer_id = one_id(t("find_customers", name="Lori Clay"))
    order = t("latest_order", customer_id=customer_id).records[0]
    lines = t("order_lines", order_id=order.id)
    products = {p.id: p for p in lines.related if p.id.startswith("PROD-")}
    facts = [f"{li.quantity} x {products[li.product_id].name}" for li in lines.records]
    return t.source_ids, [order.id, str(order.order_date), order.status.value, *facts]


def q017() -> Answered:
    t = Trace()
    amount = Decimal("12636.26")
    invoice_id = one_id(t("filter_invoices", min_amount=amount, max_amount=amount))
    chain = t("trace_invoice", invoice_id=invoice_id)
    customer = chain.related[-1]
    return t.source_ids, [invoice_id, customer.name, customer.country]


def q018() -> Answered:
    t = Trace()
    customer_id = one_id(t("find_customers", name="Mark Lloyd"))
    invoices = t("filter_invoices", customer_id=customer_id)
    unpaid = t("filter_invoices", customer_id=customer_id, paid=False)
    facts = [f"{i.id} ({money(i.amount)}) is {i.status.value}" for i in unpaid.records]
    return t.source_ids, ["No." if unpaid.count else "Yes.", f"{invoices.count} invoices", *facts]


def q019() -> Answered:
    t = Trace()
    customer_id = one_id(t("find_customers", name="Shawn Arroyo"))
    order_id = one_id(t("latest_order", customer_id=customer_id))
    invoice = t("invoice_for_order", order_id=order_id).records[0]
    return t.source_ids, [order_id, invoice.id, money(invoice.amount), str(invoice.due_date)]


def q020() -> Answered:
    t = Trace()
    product_id = one_id(t("find_products", query="Warner sticky notes"))
    buyers = t("product_buyers", product_id=product_id)
    return t.source_ids, [f"{buyers.count} customers"]


SEQUENCES = {name: fn for name, fn in dict(globals()).items() if name in golden.VERIFIERS}


def q004_follow_up() -> Answered:
    t = Trace()
    p = t("find_products", query="Hancock and Sons aluminum rod").records
    assert len(p) == 1
    return t.source_ids, [p[0].id, f"{p[0].quantity_in_stock} units left"]


def q013_follow_up() -> Answered:
    t = Trace()
    return t.source_ids, _overdue_debt(t, "Charles Lee")


FOLLOW_UPS = {"q004": q004_follow_up, "q013": q013_follow_up}


def test_every_golden_question_has_a_tool_sequence():
    assert set(SEQUENCES) == set(golden.VERIFIERS)
    assert set(FOLLOW_UPS) == set(golden.FOLLOW_UP_VERIFIERS)


@pytest.mark.parametrize("qid", sorted(golden.VERIFIERS))
def test_tool_sequence_cites_the_verified_records_and_facts(qid, corpus):
    expected_sources, expected_facts = golden.VERIFIERS[qid](corpus)
    sources, facts = SEQUENCES[qid]()

    assert sources == expected_sources
    assert not [f for f in facts if f not in expected_facts]


@pytest.mark.parametrize("qid", sorted(golden.FOLLOW_UP_VERIFIERS))
def test_follow_up_tool_sequence_matches_the_verified_answer(qid, corpus):
    expected_sources, expected_facts = golden.FOLLOW_UP_VERIFIERS[qid](corpus)
    sources, facts = FOLLOW_UPS[qid]()

    assert sources == expected_sources
    assert not [f for f in facts if f not in expected_facts]


@pytest.mark.parametrize("qid", sorted(golden.CANDIDATES))
def test_ambiguous_names_return_every_candidate(qid, corpus):
    expected = set(golden.CANDIDATES[qid](corpus))
    query = {"q004": ("find_products", "aluminum rods"), "q013": ("find_customers", "Lee")}
    name, text = query[qid]
    result = call(name, **({"query": text} if name == "find_products" else {"name": text}))
    labels = {r.brand if name == "find_products" else r.name for r in result.records}

    assert labels == expected
