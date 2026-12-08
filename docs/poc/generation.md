# Track A: generation

Read [README.md](README.md) (rules and contract) first.

## Goal

Given a question, the conversation so far, and **evidence** (retrieved chunks and/or structured tool results, each tied to record IDs), produce a grounded answer that cites the record IDs it used, through a provider abstraction that makes swapping Claude for another provider a config change (ARCHITECTURE.md §2, "Generation LLM").

## Build

- `src/erp_rag/generation/llm.py`:
  - an `LLMProvider` base class (Strategy pattern, DevRoadmap code-style note) with one method to complete a chat;
  - `ClaudeProvider`, via `langchain-anthropic` (already installed), reading `ANTHROPIC_API_KEY` from the environment;
  - **`GeminiProvider` (added 2026-12-08, the POC default):** via `langchain-google-genai`, reading `GOOGLE_API_KEY`. The owner chose Gemini's free tier for the POC; Claude stays implemented for the comparison after it. The dependency is added on `main` first: merge `main` into this branch before writing it. Check Google's current docs for the free-tier model names, default to a strong Flash-class model, configurable by `ERP_RAG_GEMINI_MODEL`. The default provider is configurable by `ERP_RAG_LLM_PROVIDER` (`gemini` by default);
  - a `get_provider(name)` registry, mirroring `CHUNKING_STRATEGIES`.

  Leave OpenAI as a documented extension point, not an implementation: `langchain-openai` isn't installed, and adding dependencies is outside this track.
  **Before writing the Claude code, load the `claude-api` skill** for current model IDs and SDK usage. Default model configurable by environment variable, with a sensible current default.
- `src/erp_rag/generation/prompts.py`: builds the answer prompt from question, history and evidence. The rules it must encode:
  - Answer **only** from the evidence, and cite the record IDs used.
  - If the evidence doesn't contain the answer, say so plainly: no guessing.
  - The **clarify-first rule** (ARCHITECTURE.md §4c): when a name or reference matches several records, give a one-line explanation and a clarifying question with **at most 3 example options**, never the full list unless the user asks for it. Flag it as a clarification, so `Answer.needs_clarification` can be set.
  - Dates are relative to `as_of` (passed in), never the real clock.
- `src/erp_rag/generation/answer.py`: `generate_answer(question, evidence, history, as_of, provider) -> Answer`, using the `Answer` type from `erp_rag.agent.pipeline`. It should return structured output: the text, the cited IDs (only IDs present in the evidence) and the clarification flag. Choose a robust way to get structured output from Claude; the skill has guidance.
- `scripts/ask.py`: a manual smoke script, `docker compose run --rm backend python scripts/ask.py "question"`. It uses hybrid retrieval (`build_hybrid_index` with `load_chunks("hierarchical")`, `hybrid_search`, top 10) as the evidence, plus `generate_answer`. It needs the API key and **exits with a clear message if it's missing**. Lookups and simple multi-hop questions only: filter and aggregation come with track D's filtered retrieval.

## Tests (`tests/generation/`), all without network calls

- A fake provider (canned responses) to test `generate_answer` end to end:
  - citations limited to IDs that were in the evidence;
  - "not in the evidence" handled;
  - the clarification flag set.
- Prompt-builder tests: evidence and record IDs included, the clarify-first rule and the 3-option limit stated, `as_of` included, history included.
- Provider registry: unknown name fails loudly.
- **No test may need an API key** (`GOOGLE_API_KEY` or `ANTHROPIC_API_KEY`). CI has none.

## Done when

All tests pass in Docker, ruff is clean, and (if the owner has added the key to this worktree's `.env`) `scripts/ask.py` answers q001, q003 and q017 correctly with citations. Put the transcripts in the PR.
