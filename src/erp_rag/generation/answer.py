"""Grounded answer generation: question + evidence + history in, `Answer` out.

The model returns structured output (`GeneratedAnswer`), never free text to parse.
Its citations are then checked against the evidence: an ID the model cites that no
evidence block contains is dropped, so `Answer.source_ids` only ever holds records the
answer could actually have read.
"""

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from erp_rag.agent.pipeline import Answer, Turn
from erp_rag.generation.llm import LLMProvider
from erp_rag.generation.prompts import Evidence, build_answer_prompt


class GeneratedAnswer(BaseModel):
    """What the model must return (the structured-output schema)."""

    answer: str = Field(description="The reply shown to the user.")
    cited_ids: list[str] = Field(
        description="Every record ID from the evidence that the reply relies on."
    )
    outcome: Literal["answered", "not_in_evidence", "clarification"] = Field(
        description=(
            '"answered" for a final answer, "not_in_evidence" when the evidence does not '
            'contain the answer, "clarification" when the reply is a clarifying question.'
        )
    )


def grounded_ids(cited: list[str], evidence: list[Evidence]) -> list[str]:
    """The cited IDs present in the evidence, deduplicated, in citation order."""
    available = {source_id for item in evidence for source_id in item.source_ids}
    return list(dict.fromkeys(source_id for source_id in cited if source_id in available))


def generate_answer(
    question: str,
    evidence: list[Evidence],
    history: list[Turn] | None,
    as_of: date,
    provider: LLMProvider,
) -> Answer:
    system, messages = build_answer_prompt(question, evidence, history, as_of)
    generated = provider.complete(system, messages, GeneratedAnswer)
    return Answer(
        text=generated.answer,
        source_ids=grounded_ids(generated.cited_ids, evidence),
        needs_clarification=generated.outcome == "clarification",
    )
