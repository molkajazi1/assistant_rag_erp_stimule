# POC plan: parallel tracks

Goal: a working proof of concept as fast as possible. A question typed in a chat UI goes through a FastAPI service to an **agentic RAG** agent, and Claude writes an answer citing the records it used. The agent's evidence comes from retrieval: hybrid search with metadata filters, complete filtered retrieval, multi-hop hops and a sufficiency check (ARCHITECTURE.md §4d). The answers are scored on the 20 golden questions.

The work is split into **three independent tracks**, each in its own git worktree, branch and Claude Code session, then **one integration step** once they're merged.

| Track | Branch | Worktree folder | Owns (only these paths) | Brief |
|---|---|---|---|---|
| A. Generation | `feature/generation` | `../rag-erp-generation` | `src/erp_rag/generation/`, `tests/generation/`, `scripts/ask.py` | [generation.md](generation.md) |
| B. Structured tools: **done, kept as an unmerged reference branch** (the exact-answer baseline for evaluations, ARCHITECTURE.md §4d mode C) | `feature/tools` | `../rag-erp-tools` | `src/erp_rag/agent/tools/`, `tests/agent/tools/` | [tools.md](tools.md) |
| C. API + UI | `feature/api-ui` | `../rag-erp-api` | `src/erp_rag/api/`, `tests/api/`, `ui/` | [api-ui.md](api-ui.md) |
| D. Agentic RAG (after A and C are merged) | `feature/agent` | a new worktree | `src/erp_rag/agent/` (except `pipeline.py`'s signature), chunk metadata in `src/erp_rag/indexing/` and `retrieval/`, `scripts/run_eval.py`, `eval/reports/poc_eval.md` | written when A and C are merged; its design is ARCHITECTURE.md §4d (POC core: techniques 1, 2, 3 and 7) |

Phase 5 and 6 (embedding and reranker benchmarks) are deferred until after the POC. They can run later as another parallel track: they only touch `indexing/`, `retrieval/` and `eval/reports/`.

## Rules for every track session

1. **Read first:** `CLAUDE.md`, this file, your brief. ARCHITECTURE.md for any design question.
2. **Stay inside your owned paths.** In particular, never edit:
   - `pyproject.toml`, `poetry.lock`, `Dockerfile`, `docker-compose.yml`, `.github/`;
   - `README.md`, `CLAUDE.md`, `DevRoadmap.md`, `ARCHITECTURE.md`, `architecture-overview.md`, `docs/poc/`;
   - another track's paths, or the contract in `src/erp_rag/agent/pipeline.py`.

   Every dependency the POC needs is already in the lock file and the Docker image. If you believe a shared file must change, **stop and tell the project owner** what and why. The main session applies shared changes, and updates the docs when your branch is merged. Put anything the docs should say in your PR description.
3. **Run everything in Docker**, from your worktree folder:
   - `docker compose run --rm backend pytest` (all tests; add `tests/<your folder>` to run yours)
   - `docker compose run --rm backend sh -c "ruff check . && ruff format --check ."` (worktrees have no local `.venv`)

   Each worktree gets its own containers and Chroma data. The embedding model cache is shared. If you start long-running services (`api`, `ui`, `notebook`), set different `API_PORT` / `UI_PORT` / `NOTEBOOK_PORT` in that worktree's `.env` so two stacks can run side by side.
4. **Project rules still apply:**
   - no real ERP data;
   - the corpus never reads the real clock (use `CORPUS_REFERENCE_DATE` / an `as_of` argument);
   - plain functions unless a class holds real state;
   - tests for everything you add;
   - English, no em dashes.
5. **Deliver:**
   - commit with `/commit` (secret scan included);
   - push your branch with `/push` (`git push -u origin <branch>` for the first push);
   - report back the pull-request link GitHub prints on the first push, with a ready-to-paste PR description: what was built, the test results, any doc notes, and anything left open. (The GitHub CLI isn't installed here, so the project owner opens the PR from that link.)

   **Don't merge anything yourself:** the project owner reviews and merges.

## The contract between tracks

`src/erp_rag/agent/pipeline.py` (on `main`) holds the one function every consumer calls:

```python
def answer_query(question: str, history: list[Turn] | None = None) -> Answer: ...


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class Answer(BaseModel):
    text: str
    source_ids: list[str]
    needs_clarification: bool
```

Today it returns a fixed placeholder answer. The integration step (D) replaces its body with the agentic RAG agent. Track C builds against this signature, and track A provides the generation D wires in. Track B's tools stay on their branch, as the evaluation reference. If your track needs the contract to change, say so in your PR; don't edit it.

## Running the sessions

From the main folder (`assistant-rag-erp-simule`), the worktrees are created with:

```bash
git worktree add ../rag-erp-generation -b feature/generation
git worktree add ../rag-erp-tools      -b feature/tools
git worktree add ../rag-erp-api        -b feature/api-ui
```

Then open each folder in its own Claude Code session (VS Code window, or the desktop app with split view) and start it with: *"Read docs/poc/README.md and your brief docs/poc/\<track\>.md, then do the track."* Copy `.env` into a worktree only if that track needs the API key (A, and D later): it's gitignored, so worktrees don't get it automatically.
