"""Provider registry and Claude provider set-up. No network: nothing here calls the API,
and a fake key is used where a key is needed at all."""

import pytest

from erp_rag.agent.pipeline import Turn
from erp_rag.generation.answer import GeneratedAnswer
from erp_rag.generation.llm import (
    DEFAULT_CLAUDE_MODEL,
    DEFAULT_GEMINI_MODEL,
    GEMINI_MAX_RETRIES,
    GEMINI_TIMEOUT_SECONDS,
    LLM_PROVIDERS,
    ClaudeProvider,
    GeminiProvider,
    MissingAPIKeyError,
    ProviderError,
    get_provider,
    to_langchain_messages,
)


def test_unknown_provider_fails_loudly_listing_valid_names():
    with pytest.raises(ValueError, match=r"Unknown LLM provider 'gpt-9'.*claude"):
        get_provider("gpt-9")


def test_gemini_and_claude_are_registered():
    assert LLM_PROVIDERS == {"gemini": GeminiProvider, "claude": ClaudeProvider}


@pytest.mark.parametrize(
    ("name", "key"), [("gemini", "GOOGLE_API_KEY"), ("claude", "ANTHROPIC_API_KEY")]
)
def test_missing_api_key_fails_with_a_clear_message(monkeypatch, name, key):
    monkeypatch.delenv(key, raising=False)

    with pytest.raises(MissingAPIKeyError, match=f"{key} is not set"):
        get_provider(name)


@pytest.fixture
def fake_key(monkeypatch):
    """Fake keys and no model overrides: provider objects build, nothing is sent."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.setenv("GOOGLE_API_KEY", "not-a-real-key")
    for name in (
        "ERP_RAG_LLM_PROVIDER",
        "ERP_RAG_CLAUDE_MODEL",
        "ERP_RAG_CLAUDE_EFFORT",
        "ERP_RAG_GEMINI_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)


def test_default_provider_is_gemini(fake_key):
    provider = get_provider()

    assert isinstance(provider, GeminiProvider)
    assert provider.model == DEFAULT_GEMINI_MODEL


def test_default_provider_is_configurable_by_env(fake_key, monkeypatch):
    monkeypatch.setenv("ERP_RAG_LLM_PROVIDER", "claude")

    assert isinstance(get_provider(), ClaudeProvider)


def test_empty_env_settings_mean_the_defaults(fake_key, monkeypatch):
    """`.env` lines like `ERP_RAG_LLM_PROVIDER=` reach the container as empty strings."""
    monkeypatch.setenv("ERP_RAG_LLM_PROVIDER", "")
    monkeypatch.setenv("ERP_RAG_GEMINI_MODEL", "")

    assert get_provider().model == DEFAULT_GEMINI_MODEL


def test_unknown_provider_from_env_fails_loudly(fake_key, monkeypatch):
    monkeypatch.setenv("ERP_RAG_LLM_PROVIDER", "gemnii")

    with pytest.raises(ValueError, match="Unknown LLM provider 'gemnii'"):
        get_provider()


def test_gemini_model_is_configurable_by_env(fake_key, monkeypatch):
    monkeypatch.setenv("ERP_RAG_GEMINI_MODEL", "gemini-3.5-flash-lite")

    assert get_provider("gemini").model == "gemini-3.5-flash-lite"


def test_gemini_request_uses_native_json_schema_output(fake_key):
    """The structured-output binding (not sent) asks Gemini for JSON matching the schema."""
    provider = GeminiProvider()
    structured = provider._chat.with_structured_output(GeneratedAnswer, method="json_schema")

    kwargs = structured.first.kwargs
    assert kwargs["response_mime_type"] == "application/json"
    assert "cited_ids" in str(kwargs["response_json_schema"])


def test_gemini_requests_are_bounded(fake_key):
    """An overloaded free-tier model must fail with its error, not hang the caller."""
    chat = GeminiProvider()._chat

    assert chat.timeout == GEMINI_TIMEOUT_SECONDS
    assert chat.max_retries == GEMINI_MAX_RETRIES


def test_claude_model_has_a_default_and_an_env_override(fake_key, monkeypatch):
    assert get_provider("claude").model == DEFAULT_CLAUDE_MODEL

    monkeypatch.setenv("ERP_RAG_CLAUDE_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("ERP_RAG_CLAUDE_EFFORT", "low")
    provider = get_provider("claude")

    assert provider.model == "claude-sonnet-5-5"
    assert provider.effort == "low"


def test_claude_request_uses_native_structured_output(fake_key):
    """The request built for the API (not sent) constrains the reply to the schema
    and doesn't rely on forced tool calling."""
    provider = ClaudeProvider()
    structured = provider._chat.with_structured_output(GeneratedAnswer, method="json_schema")
    messages = to_langchain_messages("rules", [Turn(role="user", content="q")])

    payload = provider._chat._get_request_payload(messages, **structured.first.kwargs)

    assert payload["model"] == DEFAULT_CLAUDE_MODEL
    assert payload["output_config"]["format"]["type"] == "json_schema"
    assert "cited_ids" in str(payload["output_config"]["format"]["schema"])
    assert payload["output_config"]["effort"] == "medium"
    assert "tool_choice" not in payload
    assert payload["system"] == "rules"
    assert payload["fallbacks"] == "default"
    assert payload["betas"] == ["server-side-fallback-2026-07-01"]


def test_turns_convert_to_langchain_roles():
    converted = to_langchain_messages(
        "sys", [Turn(role="user", content="a"), Turn(role="assistant", content="b")]
    )

    assert [m.type for m in converted] == ["system", "human", "ai"]
    assert [m.content for m in converted] == ["sys", "a", "b"]


class RaisingChat:
    """Stands in for a LangChain chat model whose API call fails."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def with_structured_output(self, schema, method):
        return self

    def invoke(self, messages):
        raise self.error


def overloaded_gemini_error():
    from google.genai.errors import ServerError

    return ServerError(
        504,
        {
            "error": {
                "code": 504,
                "message": "Deadline expired before operation could complete.",
                "status": "DEADLINE_EXCEEDED",
            }
        },
    )


def anthropic_error():
    from anthropic import AnthropicError

    return AnthropicError("Overloaded")


def langchain_timeout():
    from langchain_core.exceptions import ModelTimeoutError

    return ModelTimeoutError("Request timed out after 90 s")


@pytest.mark.parametrize(
    ("provider_class", "make_error", "expected"),
    [
        (GeminiProvider, overloaded_gemini_error, "504 DEADLINE_EXCEEDED"),
        (GeminiProvider, langchain_timeout, "timed out"),
        (ClaudeProvider, anthropic_error, "Overloaded"),
        (ClaudeProvider, langchain_timeout, "timed out"),
    ],
)
def test_api_failures_become_one_line_provider_errors(
    fake_key, provider_class, make_error, expected
):
    provider = provider_class()
    provider._chat = RaisingChat(make_error())

    with pytest.raises(ProviderError) as error_info:
        provider.complete("rules", [Turn(role="user", content="q")], GeneratedAnswer)

    message = str(error_info.value)
    assert message.startswith(f"{provider.name} ({provider.model}) failed:")
    assert expected in message
    assert "\n" not in message


@pytest.mark.parametrize("provider_class", [GeminiProvider, ClaudeProvider])
def test_bugs_are_not_wrapped_as_provider_errors(fake_key, provider_class):
    provider = provider_class()
    provider._chat = RaisingChat(KeyError("a bug in our code"))

    with pytest.raises(KeyError):
        provider.complete("rules", [Turn(role="user", content="q")], GeneratedAnswer)
