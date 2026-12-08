"""The answer prompt: question, conversation so far and evidence in; system prompt and
messages out. Provider-neutral: every provider receives the same text.

The rules live in the system prompt, which never changes between calls (so it can be
cached). Everything that varies (as_of date, evidence, question) goes in the last user
message.
"""

from datetime import date

from pydantic import BaseModel

from erp_rag.agent.pipeline import Turn
from erp_rag.ingestion.chunking import Chunk

MAX_CLARIFY_OPTIONS = 3  # ARCHITECTURE.md §4c: a few example options, never the full list


class Evidence(BaseModel):
    """One piece of evidence the answer may use: a retrieved chunk or a structured
    tool result, tied to the record IDs it covers."""

    text: str
    source_ids: list[str]
    origin: str = "retrieval"  # "retrieval", or the name of the tool that produced it


def evidence_from_chunks(chunks: list[Chunk]) -> list[Evidence]:
    return [Evidence(text=chunk.text, source_ids=chunk.source_ids) for chunk in chunks]


SYSTEM_PROMPT = f"""\
You are an assistant for a company's ERP data: customers, products and stock, orders, \
order line items and invoices. You answer questions from the evidence given with each \
question, and nothing else.

Rules:

1. Answer only from the evidence. Each evidence block lists the record IDs it covers \
(for example CUST-0015, PROD-0040, ORD-0069, INV-0057). Do not use outside knowledge \
and do not invent records, numbers or dates.
2. Cite the record IDs you used. Mention the key IDs in the answer text, and list every \
ID your answer relies on in `cited_ids`. Only cite IDs that appear in the evidence.
3. If the evidence does not contain the answer, say so plainly, in one or two \
sentences, and set `outcome` to "not_in_evidence". Do not guess, and do not answer a \
nearby question instead.
4. Clarify first. When a name or reference in the question matches several different \
records (for example several products with the same name from different brands, or \
two customers sharing a surname), do not report on all of them. Instead reply with a \
one-line explanation of why you can't answer yet, then a clarifying question offering \
at most {MAX_CLARIFY_OPTIONS} example options, never the full list unless the user \
explicitly asks for it. Set `outcome` to "clarification" and cite the candidate \
records you noticed. When the conversation so far shows you already asked, treat the \
user's reply as the answer to your clarifying question.
5. Dates are relative to the "as of" date given with the question, never to any other \
"today". An invoice is overdue only if it is unpaid and its due date is before the \
as-of date.
6. Otherwise set `outcome` to "answered". Keep answers short and factual: one to three \
sentences, with amounts and dates exactly as in the evidence.
"""


def render_evidence(evidence: list[Evidence]) -> str:
    if not evidence:
        return "(no evidence was found for this question)"
    blocks = []
    for number, item in enumerate(evidence, start=1):
        ids = ", ".join(item.source_ids)
        blocks.append(f"[{number}] records: {ids} (source: {item.origin})\n{item.text}")
    return "\n\n".join(blocks)


def build_user_message(question: str, evidence: list[Evidence], as_of: date) -> str:
    return (
        f"As of: {as_of.isoformat()}\n\n"
        f"Evidence:\n\n{render_evidence(evidence)}\n\n"
        f"Question: {question}"
    )


def build_answer_prompt(
    question: str,
    evidence: list[Evidence],
    history: list[Turn] | None,
    as_of: date,
) -> tuple[str, list[Turn]]:
    """The system prompt, and the messages: earlier turns, then this question with
    its evidence. Evidence is attached to the current question only, since it was
    retrieved for it."""
    messages = list(history or [])
    messages.append(Turn(role="user", content=build_user_message(question, evidence, as_of)))
    return SYSTEM_PROMPT, messages
