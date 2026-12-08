# Architecture

Status: decisions locked; implementation in progress (Phases 0-4 done, POC fast track in progress, see DevRoadmap.md). Sections §4b, §4c and §4d were added during implementation. Revisit only if implementation reveals a wrong assumption below — update this file when that happens, don't let it drift out of sync with the code.

## 1. Goals recap

Two fused objectives, both required for "done":

1. An advanced RAG pipeline over a synthetic ERP corpus (invoices, stock, orders), with compared chunking strategies, hybrid search, a cross-encoder reranker, and an agentic retrieval layer.
2. A rigorous evaluation layer: golden dataset, automated metrics + LLM-as-judge, an observability tool wired in, basic red teaming, a guardrail, and a quantified before/after report.

A result without numbers behind it does not satisfy this project's definition of done — every architectural choice below exists to produce a comparison, not just a working demo.

## 2. Decisions

| Area | Decision | Why |
|---|---|---|
| Deployment model | Hybrid: local retrieval, cloud generation | Free/reproducible retrieval side (anyone can clone and run it without a cloud embedding bill); paid API only for the LLM calls that actually need top generation quality (answer synthesis, LLM-as-judge). |
| Advanced architecture | Agentic RAG | ERP questions are naturally multi-entity / multi-hop ("which customers had late invoices last quarter and what did they order") — a single retrieve-then-generate pass underperforms here. An LLM-driven planner that decomposes into sub-queries and picks tools (structured filter vs. semantic search vs. aggregation) is the right fit. *Refined 2026-11-20 (§4d): the tools are retrieval tools (hybrid search with metadata filters, complete filtered retrieval, ID-linked hops, a generic calculator), not hand-written query functions per question type.* |
| Orchestration | LangGraph | Agentic RAG needs an explicit state machine (plan → retrieve → check sufficiency → re-plan or answer). LangGraph gives that without hiding the control flow the way a fully implicit agent framework would; LangChain components (loaders, retrievers) are used underneath where they save real work, not as a black box. |
| Corpus / query language | English only | Simplifies embedding model choice (mature English-optimized models) and widens the audience for the portfolio artifact. |
| Vector store | Chroma | Local, free, persists to disk, and has real metadata filtering — required here because ERP queries are filter-heavy ("invoices for customer X after March"), not pure semantic search. FAISS is a bare index with no filtering/persistence layer; Pinecone adds cost and a network dependency that stops reviewers from just cloning and running the repo. |
| Sparse index (hybrid search) | `rank_bm25` (BM25Okapi), in-process | No server to stand up, trivial to keep in sync with the same chunk store as Chroma. Dense + sparse results fused with Reciprocal Rank Fusion (RRF). |
| Embedding model | Benchmarked, not preselected — see [eval/reports/embedding_benchmark.md](eval/reports/embedding_benchmark.md) | Candidates: `BAAI/bge-small-en-v1.5`, `BAAI/bge-base-en-v1.5`, `intfloat/e5-small-v2`, `sentence-transformers/all-MiniLM-L6-v2`. All local/CPU/English, so the choice is decided purely by retrieval quality (context precision/recall on the golden dataset) vs. latency and index size — the same way chunking is decided (§4). |
| Reranker | Benchmarked, not preselected — see [eval/reports/reranker_benchmark.md](eval/reports/reranker_benchmark.md) | Candidates: `cross-encoder/ms-marco-MiniLM-L-6-v2`, `cross-encoder/ms-marco-MiniLM-L-12-v2`, `BAAI/bge-reranker-base`, plus a **no-reranker baseline** to quantify whether reranking is worth its added latency at all. |
| Generation LLM | Claude (Anthropic API), via `langchain-anthropic` | Cloud generation per the hybrid decision. Routed through a thin provider abstraction (not hardcoded) so swapping in OpenAI for an ablation ("does the generator model change the numbers?") is a config change, not a rewrite. *Updated 2026-12-08 (project owner): the POC runs on **Google Gemini** (free tier, via `langchain-google-genai`) behind the same abstraction, with Claude kept as an implemented provider. The final generator is chosen after the POC on measured cost, latency and answer quality on the golden set: benchmark-then-decide, like chunking.* |
| LLM-as-judge | Claude, separate prompt/config from the generator | Using the same provider is fine — the judge is a distinct prompt with its own rubric, not the same call reused. Keeping it swappable also guards against self-preference bias if that becomes a concern later. *2026-12-08: the judge's provider is decided together with the generator comparison; it stays a separate prompt and config.* |
| Automated metrics | RAGAS (faithfulness, answer relevancy, context precision, context recall) | Standard, well-documented library for exactly the metrics this project needs to quantify chunking/retrieval/reranking changes. |
| Observability | Langfuse (self-hosted via `docker-compose`, or free cloud tier) | Native LangChain/LangGraph integration matters here since the agent is built on LangGraph — traces of the plan → retrieve → re-plan loop are the debugging tool, not a nice-to-have. Langfuse also gives prompt versioning and dataset management, which doubles as the home for the golden dataset. Arize Phoenix is an equally valid swap (stronger embedding-drift visualization) if Langfuse's setup proves friction-heavy. |
| Guardrails | Custom, not a framework | Two lightweight checks: (1) input — regex + small classifier prompt to catch prompt injection and requests for another customer's data (multi-tenant leakage is the realistic ERP risk, not generic toxicity); (2) output — a groundedness check against retrieved context, refusing/"I don't know"-ing ungrounded answers. Kept custom rather than pulling in Guardrails AI / NeMo Guardrails so the mechanism is transparent and directly tied to the eval report's before/after numbers. |
| Red teaming | Small curated adversarial set + LLM-judge grading | Prompt injection attempts, cross-customer data exfiltration attempts, out-of-corpus questions (hallucination bait). Not a full `garak` run — scoped to what's realistic for a single-tenant-per-query ERP assistant. |
| Runtime environment | Docker, one container per part, orchestrated with docker-compose *(added 2026-11-11)* | Everything runs in Linux containers: `backend` (the Python pipeline, later the FastAPI app) and `chroma` (Chroma server) today, then the API, frontend, database and Langfuse as they're built. Same OS as CI, so "works on my machine" drift (a Windows C++ runtime too old for current PyTorch, Faker's platform-dependent dates) can't reach the results. Tests still run outside compose too: the vector store falls back to an embedded, on-disk Chroma when `CHROMA_HOST` isn't set, which CI uses. |
| Dependency management | Poetry | Already mastered by the project owner — no tooling-learning overhead on top of everything else. Poetry 2.0+ supports standard PEP 621 `pyproject.toml`, so the old "non-standard format" objection no longer applies. |

## 3. Pipeline

The full workflow, with every branch a question can take (blocked, out of scope, no match, ambiguous, invalid filter, empty or oversized result, insufficient evidence, loop budget, LLM failure, ungrounded answer), observability and evaluation, and the risk register (R1 to R13) with candidate guardrails:

![Agentic RAG workflow: indexing, answering a question, observability and evaluation, risk register](architecture-agentic-rag.svg)

The compact text view of the same pipeline:

```
Faker corpus generation (invoices, stock, orders → CSV/JSON)
        │
        ▼
Chunking  ──────────────────────────────────────────┐
  (strategies compared, see §4)                      │  compared empirically,
        │                                             │  not just implemented
        ▼                                             │
Embedding (model chosen via benchmark, §4a)           │
        │                                             │
        ▼                                             │
Indexing                                              │
  ├─ Chroma (dense vectors + metadata filters)        │
  └─ BM25 (rank_bm25, sparse)                          │
        │                                             │
        ▼                                             │
Agentic retrieval (LangGraph)                         │
  plan → {hybrid retrieve (RRF, metadata filters),    │
          complete filtered retrieval, ID hops,       │
          calculator} → sufficiency check (§4d)       │
          → re-plan or proceed                        │
        │                                             │
        ▼                                             │
Cross-encoder rerank (model chosen via benchmark, §4a)│
        │                                             │
        ▼                                             │
Output guardrail (groundedness check)                 │
        │                                             │
        ▼                                             │
Generation (LLM provider by config, cited)            │
        │                                             │
        ▼                                             │
Input guardrail sits before the planner; Langfuse traces every stage above.
                                                       │
                                                       ▼
                                        Eval layer (RAGAS + LLM-judge + golden
                                        dataset + red team set) → quantified
                                        before/after report
```

The eval layer wraps the whole pipeline rather than bolting onto the end: every chunking strategy, every retrieval config (dense-only vs. hybrid, reranked vs. not), and every guardrail toggle gets run through the same golden dataset so the before/after report is a real ablation table, not a single anecdote.

## 4. Chunking strategies to compare

This is structured tabular ERP data, not prose, so the interesting comparison isn't the usual fixed-size-vs-semantic split:

1. **Fixed-size token chunking** — baseline/strawman, chunk raw exports by token count ignoring structure.
2. **Record-level chunking** — one chunk per invoice / order / stock item, rendered through a text template (e.g. "Invoice INV-1042 for customer Acme Corp, dated 2026-03-01, total $1,240, status: paid, line items: ..."). Expected winner for this domain — preserves the atomic unit a query is usually about.
3. **Hierarchical chunking** — header/summary chunk + separate line-item chunks, linked by ID, for documents with many line items where record-level chunks would get too large.

**Considered and deliberately dropped: semantic (embedding-breakpoint) chunking.** This technique's value is finding topic drift in flowing prose — our data has no topics, only discrete facts connected by explicit foreign keys. Giving it something to chunk would have meant inventing a free-text field (e.g. `Order.notes`) that doesn't otherwise belong in the schema, purely to justify the technique — forcing a feature to fit a pre-chosen method rather than the reverse. Since the FK relationships are already perfect, known structure, relying on inferred embedding similarity instead would be strictly worse than what strategies 2-3 already do by using that structure directly. Not benchmarked, on principle, not just skipped for time.

Each remaining strategy is indexed separately and run through the same golden dataset with the same retrieval/rerank config, isolating chunking as the only variable — that's the number that goes in the before/after report. Results and the final decision are recorded in [eval/reports/chunking_benchmark.md](eval/reports/chunking_benchmark.md).

## 4a. Benchmark-then-decide pattern

Chunking, embedding model, and reranker model are **all** decided this way, not preselected: shortlist candidates, run each through the same golden dataset holding everything else fixed, and record the result. This is deliberate — the project's value is the numbers behind the choices, not the choices themselves. Each stage gets its own report under `eval/reports/`, using a consistent template (objective, candidates, metrics, method, results table, decision + rationale):

- [eval/reports/chunking_benchmark.md](eval/reports/chunking_benchmark.md) — strategies in §4.
- [eval/reports/embedding_benchmark.md](eval/reports/embedding_benchmark.md) — candidates in the decision table (§2).
- [eval/reports/reranker_benchmark.md](eval/reports/reranker_benchmark.md) — candidates in the decision table (§2), including the no-reranker baseline.

These are placeholder files until each benchmark actually runs (the chunking report already holds the Phase 2 implementation notes) — they get filled in once the golden dataset and indices exist to actually run the comparisons. Don't skip straight to "pick the obvious-looking option" during implementation; the placeholder existing is a reminder to run the benchmark first.

## 4b. Time and data freshness: evaluation vs. the real product

Two different requirements that must not be confused:

- **Evaluation needs a frozen world.** The synthetic corpus is deterministic: same seed + same reference date → identical CSVs, on any day and on any machine (OS and timezone) the build runs. Faker's own `date_between()` is not portable (its random draw differs between Windows and Linux), so the generators draw dates themselves; this was caught by the first Linux CI run comparing a fresh build with the committed snapshot. The reference date (`CORPUS_REFERENCE_DATE`, 2026-10-22, the day the committed snapshot was generated) plays the role of "today" for the fictional company, so date-relative facts (order dates within "the last 12 months", invoice `overdue` status) don't drift with the calendar. Without it, golden dataset answers go stale on their own, and a benchmark delta mixes "the pipeline changed" with "the calendar moved" — the exact confound §4a exists to avoid.
- **The real product needs a live world.** Deployed against a real ERP there is no generator: records are created and updated constantly, and "today" is the real clock. The deterministic corpus is a measurement fixture, not a model of production behavior.

Design rules that follow from this:

1. **No hidden clock.** No pipeline component calls `datetime.now()` / `date.today()` directly. The current date is an explicit `as_of` input: the fixed reference date in evaluation, the real date in production. This applies to the corpus generator (Phase 1) and to the agent (Phase 7) — time-relative questions ("which invoices are overdue?") are resolved against `as_of`, never against a date frozen into the code.
2. **Time-dependent facts are derived at query time where possible.** A stored status like `overdue` is only true as of the moment it was written. In production it should be computed from `due_date`, `payment_date` and `as_of` (e.g. by the aggregation/filter tools), not trusted from the indexed chunk text, which goes stale as soon as the date moves. In the synthetic corpus the stored status is consistent with the reference date, so evaluation is unaffected.
3. **Indexes must be updatable, not only rebuildable.** Chunks keep their source record ID(s) as stable IDs, so a new or changed record can be upserted into Chroma without a full rebuild. `rank_bm25` has no incremental update, so for BM25 "update" means a rebuild from the chunk store — cheap at this corpus size. Full ERP sync is a product concern beyond the portfolio's core scope; Phase 14 demonstrates it with a simulated "live" mode, kept separate from the frozen evaluation corpus.

## 4c. Natural-language references and the clarify-first rule

Users mostly don't type IDs. They say "Warner sticky notes" (brand only partly given), "Lee" (a surname shared by two customers), or "the $12,636.26 invoice", and the assistant has to work out which records they mean. Two requirements follow, and the golden dataset tests both:

1. **Entity resolution.** The agent maps partial, natural references (name fragments, partial brand names, amounts, "latest order") to concrete record IDs before answering. IDs still work when the user gives them.
2. **Clarify first when the question is ambiguous or unclear.** When a reference matches several records (8 products are called "Aluminum Rod") or the request is too vague to answer precisely, the assistant does **not** retrieve and report on every match. It replies with:
   - a short **explanation** of why it can't answer yet ("I found 8 different products called Aluminum Rod, each from a different brand..."), then
   - a **clarifying question** offering a **few example options** (at most 3, e.g. "Which brand is it? For example, Hancock and Sons or Bryant Group."), never the full list unless the user explicitly asks for it.

   Only after the user's reply does it retrieve the detailed records and answer. **Why:** asking first keeps the retrieved context small and focused (2 candidate customers instead of 18 invoice/order chunks for "Lee"), avoids guessing, and matches how a person would handle the same question.

**In the golden dataset:** ambiguous entries carry `"ambiguous": true`. Their `expected_answer` is the explanation plus the clarifying question, and `expected_source_ids` holds only the candidate records needed to notice the ambiguity. A second turn records the user's reply (`follow_up`), the final answer (`follow_up_answer`) and the records it needs (`follow_up_source_ids`). These three fields are `null` on every other entry.

**When it's built:** the golden dataset specifies the behavior now (Phase 3). The agent implements it in Phase 7 (ambiguity detection plus a LangGraph interrupt that pauses for the user's reply), and the eval harness grades both turns in Phase 9.

## 4d. Agentic RAG: the retrieval quality toolbox

*Decided by the project owner on 2026-11-20, during the POC fast track.*

**Direction.** The agent's evidence comes from **retrieval**: it fetches only the parts of the data that concern the question, and Claude answers from them. It does **not** come from a set of hand-written query functions, one per question type. The reason: hand-written functions have to be extended for every new kind of question ("orders cancelled by region", "customers with no order in 6 months"). That doesn't fit an assistant meant for open-ended questions.

**The problem to solve inside RAG.** Pure semantic search has two hard limits, measured in the chunking benchmark:
- **Conditions:** "stock below threshold" or "due before Oct 31". Embeddings read numbers as text, so every product chunk looks equally related to "running low" (finding 4).
- **Completeness:** "Q3 payments" needs all 43 invoices, which no top k guarantees (finding 5).

The toolbox below fixes these limits **inside retrieval**, and improves accuracy and reliability overall. Every technique is an ablation: measured on the golden set, alone and combined.

| # | Technique | What it does | Fixes | When |
|---|---|---|---|---|
| 1 | **Metadata filtering (self-query retrieval)** | Every chunk carries its record's fields as Chroma metadata: type, status, dates, amounts, stock, threshold, customer and order IDs, and derived flags such as `below_reorder_threshold`. The LLM turns the question into a semantic query plus a metadata filter, and Chroma applies it. The filterable fields come from the schema, not from per-question code. | Conditions, precision | **POC core** (track D) |
| 2 | **Complete filtered retrieval + a generic calculator** | With a filter, fetch **every** matching chunk, not a top k. Counts and sums over them go through one generic calculation step, because LLMs miscount long lists. | Completeness, aggregation accuracy | **POC core** (track D) |
| 3 | **Iterative multi-hop retrieval** | Retrieve, read, then retrieve the next hop from what was found: an order chunk leads to the chunks whose metadata says `order_id = ORD-...`. | Multi-hop, chunking issue #3 | **POC core** (track D) |
| 4 | **Chunk enrichment (contextual retrieval)** | Add context to chunks at indexing time: invoice chunks name their customer, line items carry their order's customer and date (hierarchical already does part of this). | Multi-hop recall, issue #3 | Later: after the POC, with issue #3 |
| 5 | **Query understanding** | Rewrite and decompose the question before searching: split multi-part questions, normalise amounts ("$12,636.26"), resolve periods ("Q3" to dates), expand synonyms. | Recall, the BM25 tokenizer gap | Later: Phase 7 |
| 6 | **Reranking + dynamic cutoff** | A cross-encoder rescores candidates. The number kept is chosen per question from the reranker's scores (an oracle per-question cutoff reaches F1 0.47 against 0.30 for the best fixed k). | Precision, wasted context | Later: Phase 6 |
| 7 | **Sufficiency check (corrective RAG)** | The agent grades whether the retrieved evidence answers the question, and re-plans and re-retrieves if not. This is the locked plan → retrieve → check → re-plan loop. | Reliability | **POC core** (track D) |
| 8 | **Grounding verification** | Every fact and record ID in the answer must appear in the retrieved evidence; otherwise the answer is flagged or refused. | Hallucination | Later: Phase 8 (output guardrail) |
| 9 | **Embeddings + hybrid tuning** | Benchmark the embedding model, tune RRF weights, fix BM25 tokenization. | Base recall | Later: Phase 5 |

**Measured modes for the POC evaluation** (filter and aggregation questions):

| Mode | How it works |
|---|---|
| **A. Semantic candidates + agent reasoning** | Retrieve every chunk of the matching record type, and the LLM compares and concludes. This is the project owner's proposal, tested as is. |
| **B. Metadata filter + agent reasoning** | Techniques 1 and 2: Chroma narrows by fields, the LLM reads what remains, and the calculator does the arithmetic. |
| **C. Exact structured tools (reference)** | The track B functions (`feature/tools` branch, kept unmerged). Not the agent's design: the exact-answer baseline that A and B are scored against. |

Each mode is measured on answer correctness, records missed, tokens and latency. The golden set also gains **fuzzy-wording questions** ("the Norwegian client", "something to sit on at my desk"), where exact names fail and semantic search should succeed, so the report shows what retrieval contributes.

**When data changes**, retrieval needs the index updated, not the code: chunk IDs are record IDs (§4b), so a new or changed record upserts exactly one chunk and its metadata.

## 5. Project structure

```
assistant-rag-erp-simule/
├── README.md
├── ARCHITECTURE.md
├── CLAUDE.md
├── pyproject.toml            # Poetry-managed
├── poetry.lock
├── Dockerfile                # backend image (Python 3.11, CPU-only PyTorch)
├── docker-compose.yml        # one service per part: backend, chroma, then more
├── .env.example
├── data/
│   ├── raw/                  # Faker-generated ERP exports
│   └── processed/            # chunked docs per strategy
├── src/
│   └── erp_rag/
│       ├── corpus/           # Faker generation (invoices, stock, orders)
│       ├── ingestion/        # chunking strategies, loaders
│       ├── indexing/         # embeddings, Chroma wrapper, BM25 index
│       ├── retrieval/        # hybrid retriever (RRF), reranker
│       ├── agent/            # LangGraph state machine, nodes, tools
│       ├── generation/       # LLM provider abstraction
│       ├── guardrails/       # input_guard.py, output_guard.py
│       └── observability/    # Langfuse tracing setup
├── eval/
│   ├── golden_dataset/       # qa_pairs.jsonl
│   ├── metrics/              # ragas_eval.py, llm_judge.py
│   ├── redteam/              # adversarial_prompts.jsonl
│   └── reports/              # chunking_benchmark.md, embedding_benchmark.md,
│                              # reranker_benchmark.md, + overall before/after report
├── notebooks/                # exploratory chunking/retrieval comparisons
├── tests/
└── scripts/
    ├── build_corpus.py
    ├── build_index.py
    ├── benchmark_chunking.py           # Phase 4 chunking benchmark
    ├── analyze_retrieval_cutoffs.py    # precision ceiling, per-question cutoff analysis
    ├── make_architecture_diagram.py    # regenerates architecture-agentic-rag.svg
    └── run_eval.py
```

## 6. Open items to resolve during implementation

- ~~Exact golden dataset size and query-type taxonomy~~ **Settled for the seed set (Phase 3):** 20 entries, an equal 5 per type (lookup / filter / aggregation / multi-hop), plus an `ambiguous` flag for clarify-first entries (§4c). The full size (75-150) is set in Phase 9.
- ~~Whether the BM25 index is rebuilt per chunking-strategy comparison or only for the final chosen strategy~~ **Settled (Phase 4):** rebuilt for every strategy, along with its Chroma collection. It takes seconds at this corpus size, and it keeps the ablation fair.
- Langfuse self-host (docker-compose) vs. free cloud tier — self-host is more reproducible for reviewers, cloud tier is faster to set up. Default to self-host unless it proves to be friction during setup.
- Generation LLM after the POC (2026-12-08): Gemini (POC default) against Claude and possibly others, on answer correctness, latency, tokens and cost per question, measured with the POC eval. Recorded in `eval/reports/llm_benchmark.md` when run.
- Metadata schema for chunks (§4d technique 1): which fields go into Chroma metadata, and which derived flags (e.g. `below_reorder_threshold`) are precomputed at indexing time versus compared by the LLM. Decided in track D, and measured through modes A and B.
- How the "live" mode refreshes the indexes (§4b): what triggers it (on-demand API endpoint vs. schedule) and how new/changed records are simulated. Decide in Phase 14.
