# Chunking strategy benchmark

Status: **benchmark run (Phase 4, 2026-11-11).** Recommended decision: hierarchical chunking, by a small margin over record-level (see "Decision"), awaiting the project owner's review. Raw numbers: [chunking_benchmark_results.json](chunking_benchmark_results.json). Retrieved text per question, for review by hand: [chunking_benchmark_retrievals.md](chunking_benchmark_retrievals.md).

## Objective

Determine which chunking strategy gives the best retrieval quality on the golden dataset, holding embedding model, retrieval config, and reranker fixed.

## Candidates

1. Fixed-size token chunking (baseline)
2. Record-level chunking (one chunk per invoice/order/stock item)
3. Hierarchical chunking (header/summary + line-item chunks)

See ARCHITECTURE.md §4 for the rationale behind this shortlist. A fourth candidate, semantic/embedding-breakpoint chunking, was considered and deliberately excluded (not benchmarked, not just skipped) — see ARCHITECTURE.md §4 for why: the technique targets topic drift in prose, and this corpus has no topics, only facts connected by explicit foreign keys already more reliable than inferred embedding similarity.

## Implementation notes (Phase 2)

What exists, so the benchmark in Phase 4 has a clear starting point:

- **Code:** `src/erp_rag/ingestion/chunking.py` — one pure function per strategy (`list[Record] -> list[Chunk]`), selectable by name via `CHUNKING_STRATEGIES` / `get_chunking_strategy()`. `src/erp_rag/ingestion/loaders.py` — `load_records()` reads `data/raw/` back into validated Pydantic records; `load_chunks(strategy)` loads and chunks in one call.
- **Tests:** per-strategy unit tests (boundaries, counts, rendered fields, orphan line items), a registry test that each strategy's name matches the `strategy` tag on its chunks, and a loader round-trip test (committed CSVs == fresh generator build).

Chunk counts on the full corpus (1,369 records, after the order-lifecycle fix below):

| Strategy | Chunks | Shape |
|---|---|---|
| Fixed-size | 54 | Pydantic `str()` dumps of records, concatenated and cut every 200 words; 9 to 41 records per chunk, some chunks mix entity types |
| Record-level | 1,369 | One templated sentence per record, customer/product IDs resolved to names |
| Hierarchical | 1,369 | Same count as record-level (one chunk per record) but different content: order chunks list their line-item IDs, line-item chunks carry the order's customer and date and link to the order in `source_ids` |

**Spot check (by hand, 2026-10-26, on the corpus *before* the order-lifecycle fix — the IDs below refer to that version):** sampled one customer → order → line items → invoice chain (`CUST-0041`, `ORD-0001`, `OLI-0001..0003`, `INV-0001`), one unpaid invoice (`INV-0026`), and one fixed-size chunk. Text is readable, IDs and names resolve correctly, and the numbers are consistent (`INV-0001` amount $1,214.51 = 3 × $232.52 + $228.97 + $287.98; `INV-0026` is `pending` with a due date one day after the reference date). Fixed-size chunks start and end mid-record, as intended for the baseline.

Findings to resolve or caveat **before** the benchmark is run:

1. **Fixed-size differs from the others in two ways, not one.** It changes the boundaries (ignores records) *and* the text format (raw `id='CUST-0001' name=...` dumps, not the readable template). A gap between fixed-size and record-level would mix both effects. ARCHITECTURE.md §4 describes it as chunking "raw exports", so this matches the spec, but the report must say so, or a variant cutting the *templated* text by word count should be added to isolate boundaries alone.
2. **Words, not tokens.** ARCHITECTURE.md §4 says "fixed-size token chunking"; the code splits on whitespace words (`DEFAULT_CHUNK_SIZE = 200`). Fine for a baseline, but the doc and the code should say the same thing.
3. **Invoice chunks don't name the customer.** An invoice chunk only says "for order ORD-0001"; the customer is two hops away (invoice → order → customer). A question like "Mark Lloyd's unpaid invoices" can't match an invoice chunk by name in either record-level or hierarchical. This could be fixed in the template (resolve the customer through the order) or left for the agent's multi-hop retrieval (Phase 7) — a design decision, and one that directly affects the benchmark numbers.
4. ~~**Order status and invoice status can contradict each other.**~~ **Resolved 2026-10-26.** Order status was random and independent of invoicing (63 cancelled orders had invoices, 15 payments were dated after the reference date). Order status now follows the order's age on `as_of` (pending → confirmed → shipped → delivered, plus 8% cancelled), and only shipped/delivered orders are invoiced, with no invoice or payment dated after `as_of`. The corpus changed once (264 invoices instead of 300), before any golden answer existed.
5. *(Cosmetic)* Product prices are uniform 5 to 500 regardless of category (a ream of printer paper at $221.23), and addresses pair a US-style street with a random country. Harmless for retrieval; worth knowing when reading answers.

## Method

- **Only chunking varies.** Same corpus (1,369 records), same provisional embedding model (`BAAI/bge-small-en-v1.5`, see Phase 5), same retrieval config (hybrid: Chroma dense + BM25, each returning 50 candidates, fused with RRF k=60), no reranker yet (Phase 6).
- Each strategy is indexed from scratch (Chroma collection rebuilt, BM25 rebuilt) and run against all 20 golden questions.
- **Ambiguous questions** (q004, q013) are scored on their first turn: the candidate records the assistant needs in order to ask its clarifying question (ARCHITECTURE.md §4c).
- Run with `docker compose run --rm backend python scripts/benchmark_chunking.py`, inside the backend container against the `chroma` service. **Reproducible:** two full runs give byte-identical results and retrieved text (see finding 6 for what that took).

## Metrics

Computed from the golden `expected_source_ids`. They're exact and free, with no LLM involved. RAGAS context precision and recall, which need an LLM judge, come in Phase 9, once there is a generator. A chunk counts as relevant if it contains at least one expected record.

- **Recall:** share of the expected records covered by the retrieved chunks.
- **Hit:** at least one expected record retrieved (1 or 0).
- **MRR:** mean of 1 / rank of the first relevant chunk.
- **Precision:** share of retrieved chunks that are relevant.
- **Context words:** how much text the generator would have to read. This is the cost side of recall.

Two ways of cutting the ranking:
- **Top k** (5, 10): the usual view, but **misleading across strategies here**. Ten fixed-size chunks are about 2,000 words, ten record chunks about 150.
- **Equal word budget** (250, 1,000, 2,000 words): each strategy's hybrid ranking is taken in rank order until the budget is full. **This is the fair comparison**: same amount of text handed to the generator.

Results are broken down by query type (5 questions each), so the types that retrieval alone can't serve don't hide the differences on the ones it can.

## Results

### Overview

| Strategy | Chunks | Index build | Search latency (p50) |
|---|---|---|---|
| Fixed-size | 54 | 7.2 s | 26.5 ms |
| Record-level | 1,369 | 14.1 s | 27.7 ms |
| Hierarchical | 1,369 | 18.1 s | 27.5 ms |

Built on CPU inside the backend container. Latency doesn't separate the strategies.

### Equal word budget (hybrid): the fair comparison

Recall per query type, then hit and MRR over all 20 questions.

| Strategy | Budget | Lookup | Filter | Aggregation | Multi-hop | **All: recall** | Hit | MRR |
|---|---|---|---|---|---|---|---|---|
| Fixed-size | 250 words | 0.65 | 0.01 | 0.04 | 0.04 | **0.19** | 0.50 | 0.50 |
| Record-level | 250 words | 1.00 | 0.18 | 0.28 | 0.36 | **0.46** | 0.85 | 0.73 |
| Hierarchical | 250 words | 1.00 | 0.13 | 0.26 | 0.32 | **0.43** | 0.80 | 0.68 |
| Fixed-size | 1,000 words | 0.75 | 0.34 | 0.10 | 0.18 | **0.34** | 0.80 | 0.62 |
| Record-level | 1,000 words | 1.00 | 0.46 | 0.53 | 0.49 | **0.62** | 0.90 | 0.74 |
| Hierarchical | 1,000 words | 1.00 | 0.44 | 0.67 | 0.61 | **0.68** | 0.95 | 0.69 |
| Fixed-size | 2,000 words | 1.00 | 0.69 | 0.20 | 0.27 | **0.54** | 0.90 | 0.64 |
| Record-level | 2,000 words | 1.00 | 0.67 | 0.82 | 0.62 | **0.78** | 0.95 | 0.74 |
| Hierarchical | 2,000 words | 1.00 | 0.64 | 0.90 | 0.70 | **0.81** | 0.95 | 0.69 |

### Top k: hybrid vs. dense only vs. BM25 only (all 20 questions)

| Strategy | Mode | Recall@5 | Recall@10 | MRR@10 | Precision@10 | Words@10 |
|---|---|---|---|---|---|---|
| Fixed-size | hybrid | 0.341 | 0.540 | 0.637 | 0.285 | 1,996 |
| Fixed-size | dense | 0.349 | 0.490 | 0.621 | 0.285 | 1,991 |
| Fixed-size | BM25 | 0.440 | 0.584 | 0.728 | 0.293 | 1,776 |
| Record-level | hybrid | 0.330 | 0.402 | **0.722** | 0.205 | 146 |
| Record-level | dense | 0.336 | 0.384 | 0.625 | 0.200 | 145 |
| Record-level | BM25 | 0.323 | 0.457 | 0.574 | 0.260 | 151 |
| Hierarchical | hybrid | 0.353 | 0.400 | 0.690 | 0.220 | 174 |
| Hierarchical | dense | 0.335 | 0.400 | 0.675 | 0.235 | 173 |
| Hierarchical | BM25 | 0.363 | 0.479 | 0.610 | 0.265 | 181 |

## Findings

1. **At equal k, fixed-size looks best, and that's an artifact.** Its recall@10 (0.54) beats both record strategies (0.40), but only because it reads 13 times more text. At an equal budget it comes last everywhere: 0.34 recall at 1,000 words, against 0.62 and 0.68. Many of its ✅ marks are coincidental. A 200-word chunk holds about six products, so it "contains" an expected product without having been retrieved for it (q006 in the retrievals file).
2. **Record-level and hierarchical are close, and they trade wins.**
   - Record-level ranks the first relevant chunk higher: MRR 0.72 against 0.69, and it wins at the tightest budget (250 words).
   - Hierarchical covers more of the expected records once the budget allows: 0.68 against 0.62 at 1,000 words, 0.81 against 0.78 at 2,000. The gain comes from **aggregation and multi-hop** (0.67 against 0.53, and 0.61 against 0.49, at 1,000 words). That's what its design predicts: line-item chunks carry the order's customer and date, so "Warner sticky notes sold" or "what did Lori Clay order" can match a line item directly.
   - With 5 questions per type, one question moves a type's score by up to 0.2, and the overall gaps are 1 to 2 questions' worth. **The margin isn't decisive** and needs re-checking on the full golden set (Phase 9).
3. **Filter questions on numbers or dates can't be answered by retrieval.** q006 ("running low", quantity below threshold), q007 (shipped, not delivered), q008 (due before a date) get **0 recall for both record strategies at top 10**. Neither embeddings nor BM25 evaluate conditions like `quantity_in_stock < reorder_threshold`. The Phase 4 smoke test showed it directly: the embedding ranked an *order* above the chair with 3 in stock against a threshold of 20. **Design consequence for the agent (Phase 7):** these questions need a structured filter tool over the record fields, not semantic search. This matches ARCHITECTURE.md's planner choosing between structured filter, semantic search and aggregation.
4. **Large aggregations don't fit in any top k.** q015 needs 43 invoices, and q010 needs 18 orders. Top-10 recall is capped by construction, so these are also tool questions (an aggregation over the filtered records), not retrieval questions.
5. **Hybrid vs. each half.**
   - **Hybrid gives the best ordering:** MRR 0.722 for record-level, against 0.625 for dense and 0.574 for BM25.
   - **BM25 alone has the highest raw recall@10** (0.457 against 0.402). RRF lets some dense-only candidates push BM25 finds out of the top 10.
   - Lookups (exact IDs, names) are solved by every mode on the record strategies (recall 1.0, MRR 1.0).
   - What the reranker does to this trade-off is Phase 6's question. Weighting RRF toward BM25 is a possible ablation.
6. **Chroma's default HNSW settings made results non-reproducible. Fixed.** HNSW is an approximate search. With the defaults (low search depth, multi-threaded build), 2 of 20 questions got a different dense ranking on each rebuild, and the benchmark moved between identical runs (record-level recall@10 0.402 one run, 0.386 the next). `ChromaStore` now uses `search_ef` 500, `construction_ef` 500 and a single-threaded build. Rankings are identical across rebuilds and equal to exact brute-force cosine search (checked 20 of 20). This costs nothing measurable at this corpus size.
7. **Issue #3 shows up in the numbers.** In q019 ("Shawn Arroyo's latest order... how much is the invoice?"), both record strategies retrieve the right order first but never the invoice, because invoice chunks don't name the customer. Multi-hop agent retrieval (Phase 7) or resolving the customer in the invoice template would fix it. That's still an open design decision.

## Caveats

- **Fixed-size changes two variables** (implementation note 1): the boundaries and the text format (raw Pydantic dumps). Its loss can't be attributed to boundaries alone. The decision doesn't depend on that, since fixed-size loses at every budget, but a "templated text cut every 200 words" variant would isolate the boundary effect.
- **Words, not tokens** (note 2): budgets and chunk sizes are whitespace words.
- **Sequential ablation:** the chosen strategy is the best *given* `bge-small-en-v1.5` and no reranker. That's not proven optimal under every embedding model and reranker (DevRoadmap Phase 4 advice). Phase 5 re-indexes only the winner.
- **20 questions:** differences under about 0.05 overall, or 0.2 within a query type, are within one question's worth of noise.
- **ID-based metrics** measure whether the right records were retrieved, not whether an answer would be correct. Answer quality comes in Phase 9.

## Possible future ablation: overlap on fixed-size chunking

`fixed_size_chunk()` (`src/erp_rag/ingestion/chunking.py`) deliberately has no overlap between chunks — kept maximally naive so the baseline/strawman comparison against the other strategies is as unambiguous as possible (no record-awareness of any kind). Overlapping chunks (consecutive chunks sharing some words at their boundary) is a well-known, still-fully-naive refinement real systems commonly use (e.g. LangChain's default text splitter ships with overlap) to soften the "context lost at a hard boundary" problem, without needing any record structure awareness.

Worth trying as a follow-up *if* record-level chunking (or the others) doesn't win by much — would tell us whether a cheap, structure-agnostic fix closes most of the gap, or whether genuinely respecting record boundaries is what actually matters. Not implemented now, on purpose — see DevRoadmap.md Phase 2 discussion.

## Decision

**Recommended: hierarchical chunking.** Awaiting the project owner's review.

**Rationale:**
- **Fixed-size is out.** It loses at every equal word budget, by 0.27 to 0.34 recall at 1,000 and 2,000 words. Its top-k advantage is an artifact of chunk size (finding 1).
- **Hierarchical over record-level, by a small margin.** The deciding metric is **recall at a realistic context budget (1,000 to 2,000 words)**, not MRR. A missing record can't be recovered by anything downstream, while ordering is exactly what the Phase 6 reranker exists to fix. Hierarchical leads on recall (0.68 against 0.62, and 0.81 against 0.78), and specifically on the hard types (aggregation and multi-hop), for the reason its design predicts.
- **The margin is 1 to 2 questions**, so this decision should be re-checked when the golden set grows (Phase 9). If record-level overtakes it there, switching is a config change: the strategy is selected by name.
