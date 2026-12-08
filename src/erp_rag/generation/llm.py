"""LLM providers behind one interface, so the generator (and later the judge) can be
swapped by name: ARCHITECTURE.md §2, "Generation LLM".

Gemini (free tier) is the default for the POC and development; Claude is implemented
for the post-POC comparison and deployment. Pick one with `ERP_RAG_LLM_PROVIDER`.

Strategy pattern: every provider implements `complete()`, which takes a system prompt,
the conversation as `Turn`s, and a Pydantic schema, and returns an instance of that
schema. Asking every provider for structured output (instead of free text to parse)
keeps the answer's citations and clarification flag reliable whatever the model.

Adding a provider (e.g. OpenAI for the generator ablation) means one subclass plus one
entry in `LLM_PROVIDERS`. `langchain-openai` isn't installed yet, so OpenAI is left as
that documented extension point:

    class OpenAIProvider(LLMProvider):
        def __init__(self, model: str | None = None) -> None:
            from langchain_openai import ChatOpenAI
            self._chat = ChatOpenAI(model=model or os.environ.get(...))

        def complete(self, system, messages, output_schema):
            structured = self._chat.with_structured_output(output_schema, method="json_schema")
            return structured.invoke(to_langchain_messages(system, messages))
"""

import os
from abc import ABC, abstractmethod
from typing import TypeVar

from langchain_core.exceptions import LangChainException
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from pydantic import BaseModel

from erp_rag.agent.pipeline import Turn

T = TypeVar("T", bound=BaseModel)

PROVIDER_ENV = "ERP_RAG_LLM_PROVIDER"
DEFAULT_PROVIDER = "gemini"

GEMINI_MODEL_ENV = "ERP_RAG_GEMINI_MODEL"
# Stable and on the free tier. gemini-3.8-flash is stronger, but on 2026-12-08 its free
# tier answered 503 "high demand" / 504 most of the time; 3.6 answered in about 2 s.
DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
# Bounded, so an overloaded model fails in minutes with Google's error, not hangs forever.
GEMINI_TIMEOUT_SECONDS = 90
GEMINI_MAX_RETRIES = 2

DEFAULT_CLAUDE_MODEL = "claude-opus-5-5"
DEFAULT_CLAUDE_EFFORT = "medium"  # this model's own default, set explicitly so it's visible
CLAUDE_MODEL_ENV = "ERP_RAG_CLAUDE_MODEL"
CLAUDE_EFFORT_ENV = "ERP_RAG_CLAUDE_EFFORT"
CLAUDE_MAX_TOKENS = 16000  # non-streaming request: generous, still well under the SDK timeout
# On a safety-classifier decline, the API reruns the request on a fallback model it picks.
REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"


class MissingAPIKeyError(RuntimeError):
    """The provider's API key isn't set in the environment."""


class ProviderError(RuntimeError):
    """The provider's API call failed: overloaded model (503/504), rate limit, timeout,
    refusal, unparseable output. One type for every provider, so callers catch this
    instead of each SDK's own errors, and bugs in our code still surface as tracebacks."""


MAX_ERROR_DETAIL = 300  # characters of the provider's own message kept in ProviderError


def require_env(name: str) -> None:
    """Fail early, with the fix in the message, when a provider's API key is missing."""
    if not os.environ.get(name):
        raise MissingAPIKeyError(
            f"{name} is not set. Add it to this folder's .env file "
            "(see .env.example); docker compose passes it to the container."
        )


def env_or(name: str, default: str) -> str:
    """An env setting, where unset and empty (`KEY=` in .env) both mean the default."""
    return os.environ.get(name) or default


class LLMProvider(ABC):
    """One chat-completion backend. Subclasses hold their client, which is real state."""

    name: str
    model: str

    @abstractmethod
    def complete(self, system: str, messages: list[Turn], output_schema: type[T]) -> T:
        """Run one chat completion and return the reply parsed into `output_schema`.

        `messages` alternate user/assistant and end with the user turn to answer.
        Raises `ProviderError` when the API call fails.
        """

    def provider_error(self, error: Exception) -> ProviderError:
        """Wrap an SDK error with the provider and model, keeping one short line of detail."""
        detail = " ".join(str(error).split())[:MAX_ERROR_DETAIL]
        return ProviderError(f"{self.name} ({self.model}) failed: {type(error).__name__}: {detail}")


def invoke_structured(
    provider: LLMProvider,
    chat: BaseChatModel,
    sdk_errors: tuple[type[Exception], ...],
    system: str,
    messages: list[Turn],
    output_schema: type[T],
) -> T:
    """Native JSON-schema structured output through a LangChain chat model, shared by the
    LangChain-backed providers. LangChain translates most SDK errors into
    `LangChainException` subclasses; `sdk_errors` catches the ones it passes through."""
    structured = chat.with_structured_output(output_schema, method="json_schema")
    try:
        return structured.invoke(to_langchain_messages(system, messages))
    except (LangChainException, *sdk_errors) as error:
        raise provider.provider_error(error) from error


def to_langchain_messages(system: str, messages: list[Turn]) -> list[BaseMessage]:
    """Turns to LangChain messages, shared by every LangChain-backed provider."""
    converted: list[BaseMessage] = [SystemMessage(system)]
    for turn in messages:
        converted.append(
            HumanMessage(turn.content) if turn.role == "user" else AIMessage(turn.content)
        )
    return converted


class ClaudeProvider(LLMProvider):
    """Claude via `langchain-anthropic`, with Claude's native structured outputs
    (`output_config.format`, constrained decoding) rather than forced tool calling,
    which current models reject."""

    name = "claude"

    def __init__(self, model: str | None = None, effort: str | None = None) -> None:
        require_env("ANTHROPIC_API_KEY")
        # Imported here so the rest of the package (and its tests) never loads the SDK.
        from anthropic import AnthropicError
        from langchain_anthropic import ChatAnthropic

        self._sdk_errors: tuple[type[Exception], ...] = (AnthropicError,)

        self.model = model or env_or(CLAUDE_MODEL_ENV, DEFAULT_CLAUDE_MODEL)
        self.effort = effort or env_or(CLAUDE_EFFORT_ENV, DEFAULT_CLAUDE_EFFORT)
        self._chat = ChatAnthropic(
            model=self.model,
            max_tokens=CLAUDE_MAX_TOKENS,
            output_config={"effort": self.effort},
            betas=[REFUSAL_FALLBACK_BETA],
            model_kwargs={"fallbacks": "default"},
        )

    def complete(self, system: str, messages: list[Turn], output_schema: type[T]) -> T:
        return invoke_structured(
            self, self._chat, self._sdk_errors, system, messages, output_schema
        )


class GeminiProvider(LLMProvider):
    """Gemini via `langchain-google-genai`, with Gemini's native JSON-schema output
    (`response_schema`), the wrapper's recommended structured-output method."""

    name = "gemini"

    def __init__(self, model: str | None = None) -> None:
        require_env("GOOGLE_API_KEY")
        from google.genai.errors import APIError
        from langchain_google_genai import ChatGoogleGenerativeAI

        self._sdk_errors: tuple[type[Exception], ...] = (APIError,)

        self.model = model or env_or(GEMINI_MODEL_ENV, DEFAULT_GEMINI_MODEL)
        self._chat = ChatGoogleGenerativeAI(
            model=self.model, timeout=GEMINI_TIMEOUT_SECONDS, max_retries=GEMINI_MAX_RETRIES
        )

    def complete(self, system: str, messages: list[Turn], output_schema: type[T]) -> T:
        return invoke_structured(
            self, self._chat, self._sdk_errors, system, messages, output_schema
        )


LLM_PROVIDERS: dict[str, type[LLMProvider]] = {
    "gemini": GeminiProvider,
    "claude": ClaudeProvider,
}


def default_provider_name() -> str:
    return env_or(PROVIDER_ENV, DEFAULT_PROVIDER)


def get_provider(name: str | None = None, **kwargs: str) -> LLMProvider:
    """Build a provider by name (default: `ERP_RAG_LLM_PROVIDER`, else Gemini), failing
    loudly on an unknown one (e.g. a typo in a config), mirroring `get_chunking_strategy`."""
    name = name or default_provider_name()
    try:
        provider_class = LLM_PROVIDERS[name]
    except KeyError:
        valid = ", ".join(LLM_PROVIDERS)
        raise ValueError(f"Unknown LLM provider {name!r}. Valid names: {valid}.") from None
    return provider_class(**kwargs)
