"""The single entry point every consumer calls: question in, grounded answer out.

This is the contract between the POC tracks (docs/poc/README.md). The API and UI
call `answer_query()` and only depend on the types below. The agent-integration
step replaces the body of `answer_query()` with the LangGraph agent (retrieval,
filter and aggregation tools, generation), without changing its signature.
"""

from typing import Literal

from pydantic import BaseModel, Field


class Turn(BaseModel):
    """One earlier message in the conversation, for multi-turn questions (clarify-first,
    ARCHITECTURE.md §4c: the user's reply to a clarifying question is a second turn)."""

    role: Literal["user", "assistant"]
    content: str


class Answer(BaseModel):
    text: str
    source_ids: list[str] = Field(
        default_factory=list, description="Record IDs the answer is based on (citations)."
    )
    needs_clarification: bool = Field(
        default=False,
        description="True when the answer is a clarifying question (§4c), not a final answer.",
    )


PLACEHOLDER_TEXT = "The assistant isn't wired in yet: this is the POC placeholder answer."


def answer_query(question: str, history: list[Turn] | None = None) -> Answer:
    """Answer one question, given the conversation so far.

    Placeholder until the agent-integration step: returns a fixed answer, so the API
    and UI can be built and tested end to end before the agent exists.
    """
    return Answer(text=PLACEHOLDER_TEXT)
