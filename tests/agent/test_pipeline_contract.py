from erp_rag.agent.pipeline import Answer, Turn, answer_query


def test_answer_query_returns_an_answer_for_a_single_turn():
    answer = answer_query("What is the status of invoice INV-0057?")

    assert isinstance(answer, Answer)
    assert answer.text


def test_answer_query_accepts_a_conversation_history():
    history = [
        Turn(role="user", content="How much does Lee owe us in overdue invoices?"),
        Turn(role="assistant", content="Which Lee do you mean?"),
    ]

    assert isinstance(answer_query("Jennifer Lee", history=history), Answer)


def test_answer_defaults_are_a_final_answer_without_citations():
    answer = Answer(text="x")

    assert answer.source_ids == []
    assert answer.needs_clarification is False
