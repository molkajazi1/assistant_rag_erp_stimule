"""HTTP side of the chat UI: build the request, call the API, read the answer.

Kept free of Streamlit so it can be tested in the backend image, where Streamlit isn't
installed. `app.py` holds the layout and calls these functions.
"""

import os

import httpx

DEFAULT_API_URL = "http://localhost:8080"
TIMEOUT_SECONDS = 120.0  # the agent may make several LLM calls per question


class ApiError(Exception):
    """The API couldn't answer; the message is safe to show to the user."""


def api_url() -> str:
    return os.environ.get("API_URL", DEFAULT_API_URL).rstrip("/")


def build_history(messages: list[dict]) -> list[dict]:
    """The conversation so far, as the API's `history`: role and content only.

    `messages` is the UI's chat log, whose entries also carry display fields
    (`source_ids`, `needs_clarification`) that the API doesn't take back.
    """
    return [{"role": m["role"], "content": m["content"]} for m in messages]


def build_request(question: str, messages: list[dict]) -> dict:
    return {"question": question, "history": build_history(messages)}


def ask(question: str, messages: list[dict], client: httpx.Client | None = None) -> dict:
    """Send one question with the conversation so far; return the `Answer` as a dict."""
    payload = build_request(question, messages)
    owns_client = client is None
    client = client or httpx.Client(base_url=api_url(), timeout=TIMEOUT_SECONDS)
    try:
        response = client.post("/query", json=payload)
    except httpx.HTTPError as error:
        raise ApiError(f"Couldn't reach the API at {client.base_url}: {error}") from error
    finally:
        if owns_client:
            client.close()

    if response.status_code != 200:
        raise ApiError(f"The API returned {response.status_code}: {_detail(response)}")
    return response.json()


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        return response.text[:200]
    if isinstance(detail, list):  # FastAPI validation errors
        return "; ".join(str(item.get("msg", item)) for item in detail)
    return str(detail)


def assistant_message(answer: dict) -> dict:
    """A chat-log entry for an API answer."""
    return {
        "role": "assistant",
        "content": answer["text"],
        "source_ids": answer.get("source_ids", []),
        "needs_clarification": answer.get("needs_clarification", False),
    }
