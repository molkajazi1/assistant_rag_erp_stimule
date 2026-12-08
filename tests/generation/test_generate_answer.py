from datetime import date

from pydantic import BaseModel

from erp_rag.agent.pipeline import Answer, Turn
from erp_rag.generation.answer import generate_answer, grounded_ids
from erp_rag.generation.llm import LLMProvider
from erp_rag.generation.prompts import Evidence

AS_OF = date(2026, 10, 22)


class FakeProvider(LLMProvider):
    """Canned responses: tests generation end to end with no network."""

    name = "fake"

    def __init__(self, reply: dict) -> None:
        self.reply = reply
        self.calls: list[tuple[str, list[Turn]]] = []

    def complete(self, system: str, messages: list[Turn], output_schema: type[BaseModel]):
        self.calls.append((system, messages))
        return output_schema.model_validate(self.reply)


INVOICE = Evidence(
    text="Invoice INV-0057 for order ORD-0012: due 2026-10-26, status pending.",
    source_ids=["INV-0057", "ORD-0012"],
)
CUSTOMER = Evidence(
    text="Customer CUST-0015 Elizabeth Riggs, email contrerasangela@example.net.",
    source_ids=["CUST-0015"],
)
RODS = [
    Evidence(text=f"Product {pid} Aluminum Rod by {brand}.", source_ids=[pid])
    for pid, brand in [
        ("PROD-0003", "Bryant Group"),
        ("PROD-0048", "Hancock and Sons"),
        ("PROD-0023", "Other Brand"),
    ]
]


def test_answers_with_citations_from_the_evidence():
    provider = FakeProvider(
        {
            "answer": "INV-0057 is due on 2026-10-26 and is pending.",
            "cited_ids": ["INV-0057"],
            "outcome": "answered",
        }
    )

    answer = generate_answer("When is INV-0057 due?", [INVOICE, CUSTOMER], None, AS_OF, provider)

    assert answer == Answer(
        text="INV-0057 is due on 2026-10-26 and is pending.",
        source_ids=["INV-0057"],
        needs_clarification=False,
    )


def test_citations_not_in_the_evidence_are_dropped():
    provider = FakeProvider(
        {
            "answer": "INV-0057 is pending (see also INV-9999).",
            "cited_ids": ["INV-9999", "INV-0057", "CUST-0001", "INV-0057"],
            "outcome": "answered",
        }
    )

    answer = generate_answer("Status of INV-0057?", [INVOICE], None, AS_OF, provider)

    assert answer.source_ids == ["INV-0057"]


def test_not_in_the_evidence_is_a_plain_answer_without_citations():
    provider = FakeProvider(
        {
            "answer": "The evidence doesn't contain the CEO's phone number.",
            "cited_ids": [],
            "outcome": "not_in_evidence",
        }
    )

    answer = generate_answer("What's the CEO's phone number?", [CUSTOMER], None, AS_OF, provider)

    assert answer.text == "The evidence doesn't contain the CEO's phone number."
    assert answer.source_ids == []
    assert answer.needs_clarification is False


def test_no_evidence_at_all_still_reaches_the_model():
    provider = FakeProvider(
        {"answer": "I found nothing about that.", "cited_ids": [], "outcome": "not_in_evidence"}
    )

    answer = generate_answer("Anything?", [], None, AS_OF, provider)

    assert answer.source_ids == []
    assert "no evidence" in provider.calls[0][1][-1].content


def test_clarification_sets_the_flag_and_keeps_candidate_citations():
    provider = FakeProvider(
        {
            "answer": "I found several products called Aluminum Rod. Which brand is it? "
            "For example, Hancock and Sons or Bryant Group.",
            "cited_ids": ["PROD-0003", "PROD-0048", "PROD-0023"],
            "outcome": "clarification",
        }
    )

    answer = generate_answer("How many aluminum rods are left?", RODS, None, AS_OF, provider)

    assert answer.needs_clarification is True
    assert answer.source_ids == ["PROD-0003", "PROD-0048", "PROD-0023"]


def test_history_and_evidence_are_sent_to_the_provider():
    provider = FakeProvider(
        {
            "answer": "The Aluminum Rod by Hancock and Sons (PROD-0048) has 12 units left.",
            "cited_ids": ["PROD-0048"],
            "outcome": "answered",
        }
    )
    history = [
        Turn(role="user", content="How many aluminum rods are left?"),
        Turn(role="assistant", content="Which brand is it?"),
    ]

    generate_answer("Hancock and Sons", RODS, history, AS_OF, provider)

    _, messages = provider.calls[0]
    assert messages[:2] == history
    assert messages[-1].role == "user"
    assert "PROD-0048" in messages[-1].content
    assert "Hancock and Sons" in messages[-1].content


def test_grounded_ids_keeps_citation_order_without_duplicates():
    assert grounded_ids(["ORD-0012", "INV-0057", "ORD-0012"], [INVOICE]) == [
        "ORD-0012",
        "INV-0057",
    ]
