# RAG Assistant on Simulated ERP Exports

A RAG assistant that answers natural language questions about simulated ERP documents (invoices, stock, orders). Synthetic corpus generated with Python/Faker, no real ERP access needed.

A measurable project: beyond the RAG pipeline itself (chunking, hybrid search, reranking, advanced architecture), it includes a quantified evaluation (golden dataset, automated metrics, LLM-as-judge, observability, red teaming, guardrails).

## Status

In development. Phases 0 (environment, CI), 1 (synthetic corpus), 2 (chunking strategies), 3 (seed golden dataset, 20 truth-tested questions) and 4 (hybrid retrieval, chunking benchmark: hierarchical chosen) are complete. A proof of concept (chat UI, API, an agentic RAG agent whose evidence comes from retrieval, cited answers) is being built in parallel tracks, see [docs/poc/](docs/poc/README.md): generation and the API + chat UI are merged; the agent is next. See [DevRoadmap.md](DevRoadmap.md) for the full phased plan.

## Stack

- **Retrieval**: Chroma (dense) + BM25 (sparse), fused with RRF, cross-encoder reranking. Embedding and reranker models are chosen by benchmark, not preselected — see `eval/reports/`.
- **Advanced architecture**: Agentic RAG orchestrated with LangGraph.
- **Generation**: Google Gemini (free tier) for the POC, Claude kept as a provider, behind a swappable provider abstraction. The final model is chosen by measured cost, latency and answer quality.
- **Evaluation**: golden dataset, RAGAS automated metrics, LLM-as-judge, red teaming, custom guardrails.
- **Observability**: Langfuse.
- **Tooling**: Python, Poetry for dependency management, Docker (one container per part, via docker-compose).

## Running it

Everything runs in Docker, so the only requirement is Docker itself.

```bash
docker compose build                                                  # build the backend image
docker compose run --rm backend pytest                                # run the test suite
docker compose run --rm backend python scripts/benchmark_chunking.py  # chunking benchmark
docker compose up api ui                                              # chat UI on :8501, API docs on :8080/docs
docker compose down                                                   # stop the stack
```

The stack: `backend` (the Python pipeline), `api` (FastAPI, same image), `ui` (Streamlit chat), `chroma` (the vector store), and `notebook` (Jupyter, optional). Copy `.env.example` to `.env` and add `ANTHROPIC_API_KEY` for real answers. More services join `docker-compose.yml` as the project grows.

Full rationale for each choice: [ARCHITECTURE.md](ARCHITECTURE.md).

## Claude Code usage

This project is built in collaboration with [Claude Code](https://claude.com/claude-code). Design decisions stay with the project owner; Claude Code is used to explain options, implement them, and check the result against the repo (tests, lint, data). Log of what was done, per session:

| Date | Work | Notable decisions / findings |
|---|---|---|
| 2026-09-21 / 09-23 | Pre-development: architecture, stack, and phased roadmap ([ARCHITECTURE.md](ARCHITECTURE.md), [DevRoadmap.md](DevRoadmap.md)); Poetry environment with ruff and pytest | Benchmark-then-decide for chunking, embedding and reranker instead of preselecting models |
| 2026-10-12 | Phase 0 CI kata: first GitHub Actions workflow built step by step (checkout, Python, Poetry, ruff); Pydantic schema for the corpus | `src` layout and `requires-python` fixes surfaced by the first CI runs |
| 2026-10-22 | Phase 1: seeded Faker generators for customers, products, orders, line items and invoices, with unit tests; corpus snapshot committed. Phase 2: fixed-size, record-level and hierarchical chunking with tests. CI split into parallel lint and test jobs | Semantic chunking dropped on principle: FK-linked tabular data has no topic drift to detect (ARCHITECTURE.md §4) |
| 2026-10-26 | Phase 0/1 leftovers: `ruff format --check` in CI, `workflow_dispatch`, CI pinned to Python 3.11, `.env.example`. Found and fixed a clock dependency in the corpus generators | The corpus changed depending on the day it was built (Faker `"today"`, `datetime.now()`), which would have silently invalidated golden dataset answers. Fixed with a fixed `CORPUS_REFERENCE_DATE` / `as_of` input and a freezegun test; rebuild verified byte-identical. Led to ARCHITECTURE.md §4b: frozen data for evaluation, live data and the real date for the product |
| 2026-10-26 (cont.) | Phase 2 completed: `loaders.py` (CSV back to validated records), strategy selection by name, manual spot check. Phase 1 follow-up: consistent order lifecycle. Phase 3 started: 20-question golden draft with schema and truth tests | Spot check found order and invoice statuses contradicting each other (63 cancelled orders invoiced), fixed before writing any golden answer. Equal split across query types; questions rewritten in natural language ("Warner sticky notes") at the owner's request. Truth tests verified by planting wrong answers, which exposed and fixed a too-weak check |
| 2026-10-30 | Clarify-first rule for ambiguous questions applied to the golden dataset (2-turn entries) and documented (ARCHITECTURE.md §4c); golden dataset approved, Phase 3 closed; docs resynced with the project state; architecture diagram translated to English | Owner's rule: for an ambiguous question, explain briefly and ask a clarifying question with a few example options *before* retrieving details, which keeps retrieved context small (2 candidate records instead of 18 for "Lee") |
| 2026-11-11 | Phase 4: Chroma vector store, BM25 index with an ID-preserving tokenizer, RRF hybrid retriever, retrieval metrics, unit and integration tests; chunking benchmark run (hybrid, dense-only, BM25-only, per query type). Moved the project to Docker (backend + Chroma containers) | PyTorch couldn't load on Windows (C++ runtime older than recent builds need), so everything now runs in Linux containers, like CI. Comparing strategies at equal top k was misleading (10 fixed-size chunks = 13x the text of 10 record chunks); an equal word-budget comparison reversed the ranking. Chroma's default HNSW settings made results change between identical runs; tuned to exact, byte-reproducible search. Found that numeric and date filters ("running low") can't be served by retrieval at all, so the agent needs a structured filter tool |
| 2026-11-12 / 11-20 | Chunking decision report: record precision added (the old chunk-level precision hid fixed-size's waste), k=1-10 and word-budget tables, retrieval modes explained, dynamic-cutoff analysis; hierarchical chunking chosen. POC fast track set up for parallel Claude Code sessions in git worktrees: shared dependencies and Docker services on `main`, an `answer_query()` contract, and three briefs ([docs/poc/](docs/poc/README.md)) | Fixed-size wasted about 97% of retrieved records (record precision 0.02). A perfect per-question cutoff would raise F1 from 0.30 to 0.47, but raw cosine scores can't drive it (relevant and irrelevant overlap), so the dynamic cutoff waits for the reranker. Parallel work only stays conflict-free if dependencies, Docker and docs change in one place: done on `main` before branching |
| 2026-11-20 (cont.) | Track B (structured tools) finished: 15 tools, every golden question answerable by exact queries. Direction set to agentic RAG with a retrieval quality toolbox (ARCHITECTURE.md §4d) | The owner chose retrieval over hand-written query functions: functions need extending for every new question type. Pure semantic search can't evaluate conditions or guarantee completeness, so the POC core adds metadata filtering, complete filtered retrieval, multi-hop hops and a sufficiency check. Track B stays as an unmerged branch: the exact-answer baseline that the agentic RAG modes are scored against |
| 2026-12-08 | Generation provider for the POC set to Google Gemini (free tier); Claude kept as an implemented provider | The Claude API is billed separately from a Claude subscription, and the owner wanted a free LLM to build the POC. The provider abstraction makes this a config change. The final generator is chosen after the POC on measured cost, latency and answer quality, the same benchmark-then-decide approach as chunking |
| 2026-12-08 (cont.) | Tracks A and C merged: provider abstraction (Gemini default, Claude), grounded answer prompt with citations and clarify-first, `ask.py`; FastAPI `/health` and `/query` with a Streamlit chat. 217 tests pass | Reviewed against its brief, track A answered q001 and q003 correctly with Gemini, and on q017 said the customer wasn't in the evidence instead of inventing one: retrieval missed it (chunking issue #3), which track D's multi-hop retrieval addresses. The review also caught a raw traceback when the free-tier model timed out, fixed before merging |
