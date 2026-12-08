"""scripts/ask.py's error handling, with fake providers: no network, no API key."""

import importlib.util
from datetime import date
from pathlib import Path

import pytest
from pydantic import BaseModel

from erp_rag.agent.pipeline import Answer, Turn
from erp_rag.generation.llm import LLMProvider, ProviderError
from erp_rag.generation.prompts import Evidence

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "ask.py"
AS_OF = date(2026, 10, 22)
EVIDENCE = [Evidence(text="Invoice INV-0057: due 2026-10-26, pending.", source_ids=["INV-0057"])]


def load_ask_script():
    spec = importlib.util.spec_from_file_location("ask_script", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ask = load_ask_script()


class OverloadedProvider(LLMProvider):
    """Fails like an overloaded free-tier model, after the real provider wrapped it."""

    name = "fake"
    model = "fake-flash"

    def complete(self, system: str, messages: list[Turn], output_schema: type[BaseModel]):
        raise ProviderError(
            "fake (fake-flash) failed: GoogleAPIError: 504 DEADLINE_EXCEEDED. "
            "Deadline expired before operation could complete."
        )


class WorkingProvider(LLMProvider):
    name = "fake"
    model = "fake-flash"

    def complete(self, system: str, messages: list[Turn], output_schema: type[BaseModel]):
        return output_schema.model_validate(
            {"answer": "INV-0057 is pending.", "cited_ids": ["INV-0057"], "outcome": "answered"}
        )


def test_provider_failure_exits_with_one_clear_line():
    with pytest.raises(SystemExit) as exit_info:
        ask.answer_or_exit("Status of INV-0057?", EVIDENCE, AS_OF, OverloadedProvider())

    message = exit_info.value.code
    assert isinstance(message, str)  # sys.exit(str): printed to stderr, exit status 1
    assert "\n" not in message
    assert message.startswith("Can't answer: fake (fake-flash) failed:")
    assert "504 DEADLINE_EXCEEDED" in message
    assert "Try again later" in message


def test_working_provider_returns_the_answer():
    answer = ask.answer_or_exit("Status of INV-0057?", EVIDENCE, AS_OF, WorkingProvider())

    assert answer == Answer(text="INV-0057 is pending.", source_ids=["INV-0057"])


def test_bugs_are_not_hidden_as_provider_failures():
    class BuggyProvider(WorkingProvider):
        def complete(self, system, messages, output_schema):
            raise KeyError("a bug in our code")

    with pytest.raises(KeyError):
        ask.answer_or_exit("q", EVIDENCE, AS_OF, BuggyProvider())
