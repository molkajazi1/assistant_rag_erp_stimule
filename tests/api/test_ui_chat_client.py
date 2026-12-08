"""The UI's HTTP helpers (ui/chat_client.py). They import without Streamlit, so they
run in the backend image; the Streamlit layout itself (ui/app.py) is checked by hand."""

import importlib.util
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from erp_rag.agent.pipeline import PLACEHOLDER_TEXT
from erp_rag.api.main import app

_PATH = Path(__file__).resolve().parents[2] / "ui" / "chat_client.py"
_spec = importlib.util.spec_from_file_location("chat_client", _PATH)
chat_client = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(chat_client)

MESSAGES = [
    {"role": "user", "content": "How much does Lee owe us?"},
    {
        "role": "assistant",
        "content": "Which Lee do you mean?",
        "source_ids": [],
        "needs_clarification": True,
    },
]


def mock_client(handler) -> httpx.Client:
    return httpx.Client(base_url="http://api.test", transport=httpx.MockTransport(handler))


def test_build_history_keeps_only_role_and_content():
    assert chat_client.build_history(MESSAGES) == [
        {"role": "user", "content": "How much does Lee owe us?"},
        {"role": "assistant", "content": "Which Lee do you mean?"},
    ]


def test_build_request_for_a_first_question_has_an_empty_history():
    assert chat_client.build_request("Hi", []) == {"question": "Hi", "history": []}


def test_ask_posts_the_question_and_history_and_returns_the_answer():
    seen = []

    def handler(request):
        seen.append((request.url.path, request.read()))
        return httpx.Response(200, json={"text": "ok", "source_ids": ["INV-1"]})

    answer = chat_client.ask("Jennifer Lee", MESSAGES, client=mock_client(handler))

    assert answer == {"text": "ok", "source_ids": ["INV-1"]}
    path, body = seen[0]
    assert path == "/query"
    assert httpx.Response(200, content=body).json() == chat_client.build_request(
        "Jennifer Lee", MESSAGES
    )


def test_ask_turns_an_api_error_into_a_readable_message():
    client = mock_client(lambda request: httpx.Response(500, json={"detail": "It broke."}))

    with pytest.raises(chat_client.ApiError, match="500: It broke."):
        chat_client.ask("q", [], client=client)


def test_ask_summarizes_validation_errors():
    detail = [{"msg": "String should have at least 1 character"}]
    client = mock_client(lambda request: httpx.Response(422, json={"detail": detail}))

    with pytest.raises(chat_client.ApiError, match="at least 1 character"):
        chat_client.ask("", [], client=client)


def test_ask_reports_an_unreachable_api():
    def handler(request):
        raise httpx.ConnectError("connection refused")

    with pytest.raises(chat_client.ApiError, match="Couldn't reach the API"):
        chat_client.ask("q", [], client=mock_client(handler))


def test_assistant_message_carries_the_display_fields():
    message = chat_client.assistant_message(
        {"text": "Which one?", "source_ids": ["C-1"], "needs_clarification": True}
    )

    assert message == {
        "role": "assistant",
        "content": "Which one?",
        "source_ids": ["C-1"],
        "needs_clarification": True,
    }


def test_api_url_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("API_URL", "http://api:8000/")
    assert chat_client.api_url() == "http://api:8000"

    monkeypatch.delenv("API_URL")
    assert chat_client.api_url() == chat_client.DEFAULT_API_URL


def test_ask_against_the_real_api_returns_the_placeholder():
    """UI client and API together, in process: the full round trip minus the browser."""
    answer = chat_client.ask("What is INV-0057?", MESSAGES, client=TestClient(app))

    assert answer["text"] == PLACEHOLDER_TEXT
    assert answer["needs_clarification"] is False
