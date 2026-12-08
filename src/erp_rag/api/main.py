"""FastAPI service: serves `answer_query()` over HTTP.

The API depends only on the pipeline contract (`erp_rag.agent.pipeline`): it calls
`answer_query()` and reuses its `Turn` and `Answer` types, so the agent can replace the
placeholder without any change here. Run it with:

    docker compose up api        # then open http://localhost:8080/docs
"""

import logging

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from erp_rag.agent import pipeline
from erp_rag.agent.pipeline import Answer, Turn

logger = logging.getLogger(__name__)

MAX_QUESTION_CHARS = 2_000
MAX_HISTORY_TURNS = 20
MAX_TURN_CHARS = 8_000

PIPELINE_ERROR_DETAIL = "The assistant failed to answer this question. Please try again."

app = FastAPI(
    title="ERP RAG assistant",
    description=(
        "Question answering over a synthetic ERP corpus (invoices, stock, orders). "
        "Try `POST /query` below: send a question, and optionally the conversation so "
        "far as `history`, to answer a clarifying question in a second turn."
    ),
    version="0.1.0",
)


class QueryRequest(BaseModel):
    question: str = Field(
        min_length=1,
        max_length=MAX_QUESTION_CHARS,
        description="The user's question.",
        examples=["What is the status of invoice INV-0057?"],
    )
    history: list[Turn] = Field(
        default_factory=list,
        max_length=MAX_HISTORY_TURNS,
        description="Earlier messages of the conversation, oldest first.",
    )

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"question": "What is the status of invoice INV-0057?", "history": []},
                {
                    "question": "Jennifer Lee",
                    "history": [
                        {
                            "role": "user",
                            "content": "How much does Lee owe us in overdue invoices?",
                        },
                        {"role": "assistant", "content": "Which Lee do you mean?"},
                    ],
                },
            ]
        }
    }


class HealthResponse(BaseModel):
    status: str


def _validate(request: QueryRequest) -> None:
    """Checks a schema can't express: blank questions and oversized history turns."""
    if not request.question.strip():
        raise HTTPException(status_code=422, detail="The question must not be blank.")
    for index, turn in enumerate(request.history):
        if len(turn.content) > MAX_TURN_CHARS:
            raise HTTPException(
                status_code=422,
                detail=f"History turn {index} is longer than {MAX_TURN_CHARS} characters.",
            )


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Liveness: the service is up. Doesn't check the vector store or the LLM."""
    return HealthResponse(status="ok")


@app.post(
    "/query",
    response_model=Answer,
    responses={500: {"description": "The pipeline failed; no internal details are returned."}},
)
def query(request: QueryRequest) -> Answer:
    """Answer one question, given the conversation so far.

    `needs_clarification` is true when the answer is a clarifying question: send the
    user's reply as the next `question`, with this exchange appended to `history`.
    """
    _validate(request)
    try:
        return pipeline.answer_query(request.question.strip(), history=request.history)
    except Exception:
        logger.exception("answer_query failed")
        raise HTTPException(status_code=500, detail=PIPELINE_ERROR_DETAIL) from None
