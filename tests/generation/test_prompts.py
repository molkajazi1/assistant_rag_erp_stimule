from datetime import date

from erp_rag.agent.pipeline import Turn
from erp_rag.generation.prompts import (
    MAX_CLARIFY_OPTIONS,
    SYSTEM_PROMPT,
    Evidence,
    build_answer_prompt,
    evidence_from_chunks,
)
from erp_rag.ingestion.chunking import Chunk

AS_OF = date(2026, 10, 22)
EVIDENCE = [
    Evidence(text="Invoice INV-0057: due 2026-10-26, pending.", source_ids=["INV-0057"]),
    Evidence(
        text="Low stock: PROD-0040 has 4 units.", source_ids=["PROD-0040"], origin="filter_stock"
    ),
]


def _user_message(question="When is INV-0057 due?", evidence=EVIDENCE, history=None):
    _, messages = build_answer_prompt(question, evidence, history, AS_OF)
    return messages[-1]


def test_evidence_text_and_record_ids_are_included():
    message = _user_message()

    assert message.role == "user"
    assert "Invoice INV-0057: due 2026-10-26, pending." in message.content
    assert "records: INV-0057" in message.content
    assert "records: PROD-0040 (source: filter_stock)" in message.content


def test_question_and_as_of_date_are_included():
    message = _user_message()

    assert "Question: When is INV-0057 due?" in message.content
    assert "As of: 2026-10-22" in message.content


def test_system_prompt_requires_grounding_and_citations():
    assert "Answer only from the evidence" in SYSTEM_PROMPT
    assert "Cite the record IDs" in SYSTEM_PROMPT
    assert "Only cite IDs that appear in the evidence" in SYSTEM_PROMPT


def test_system_prompt_handles_missing_answers_without_guessing():
    assert "does not contain the answer, say so plainly" in SYSTEM_PROMPT
    assert "Do not guess" in SYSTEM_PROMPT
    assert '"not_in_evidence"' in SYSTEM_PROMPT


def test_system_prompt_states_clarify_first_with_three_options_at_most():
    assert MAX_CLARIFY_OPTIONS == 3
    assert "Clarify first" in SYSTEM_PROMPT
    assert "at most 3 example options" in SYSTEM_PROMPT
    assert "never the full list unless the user" in SYSTEM_PROMPT
    assert '"clarification"' in SYSTEM_PROMPT


def test_system_prompt_ties_dates_to_as_of():
    assert 'relative to the "as of" date' in SYSTEM_PROMPT


def test_system_prompt_is_the_same_for_every_question():
    first, _ = build_answer_prompt("a", EVIDENCE, None, AS_OF)
    second, _ = build_answer_prompt("b", [], None, date(2025, 1, 1))

    assert first == second == SYSTEM_PROMPT


def test_history_comes_before_the_current_question():
    history = [
        Turn(role="user", content="How much does Lee owe us?"),
        Turn(role="assistant", content="Which Lee do you mean?"),
    ]

    _, messages = build_answer_prompt("Jennifer Lee", EVIDENCE, history, AS_OF)

    assert messages[:2] == history
    assert len(messages) == 3
    assert "Question: Jennifer Lee" in messages[2].content


def test_history_is_not_mutated():
    history = [Turn(role="user", content="hi"), Turn(role="assistant", content="hello")]

    build_answer_prompt("q", EVIDENCE, history, AS_OF)

    assert len(history) == 2


def test_empty_evidence_is_stated():
    assert "no evidence was found" in _user_message(evidence=[]).content


def test_evidence_from_chunks_keeps_text_and_ids():
    chunk = Chunk(text="Order ORD-0069 ...", source_ids=["ORD-0069", "CUST-0033"], strategy="x")

    assert evidence_from_chunks([chunk]) == [
        Evidence(text="Order ORD-0069 ...", source_ids=["ORD-0069", "CUST-0033"])
    ]
