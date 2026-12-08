# Chunking strategy benchmark

Status: **benchmark run (Phase 4, 2026-11-11; full decision report 2026-11-12).** Decision metric: recall within a 1,000-word context budget. **Decided: hierarchical chunking** (project owner, 2026-11-20; see "Decision"). Raw numbers: [chunking_benchmark_results.json](chunking_benchmark_results.json). Retrieved text per question, for review by hand: [chunking_benchmark_retrievals.md](chunking_benchmark_retrievals.md).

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

- **Only chunking varies.** Same corpus (1,369 records), same provisional embedding model (`BAAI/bge-small-en-v1.5`, see Phase 5), same retrieval config (Chroma dense + BM25, each returning 50 candidates, fused with RRF k=60), no reranker yet (Phase 6).
- Each strategy is indexed from scratch (Chroma collection and BM25 both rebuilt) and run against all 20 golden questions, in three retrieval modes: **hybrid** (the configuration being chosen), **dense only** and **BM25 only**, to show what each half contributes.
- **Ambiguous questions** (q004, q013) are scored on their first turn: the candidate records the assistant needs in order to ask its clarifying question (ARCHITECTURE.md §4c).
- **Reproducible:** run with `docker compose run --rm backend python scripts/benchmark_chunking.py`, inside the backend container against the `chroma` service. Two full runs give byte-identical results and retrieved text (finding 7). The dynamic-cutoff analysis is `scripts/analyze_retrieval_cutoffs.py`.

## Metrics

Computed from the golden `expected_source_ids`. They're exact and free, with no LLM involved. RAGAS context precision and recall, which need an LLM judge, come in Phase 9. A chunk counts as **relevant** if it contains at least one expected record.

| Metric | Question it answers |
|---|---|
| **Recall** | Of the records the answer needs, what share was retrieved? |
| **Record precision** | Of the records handed to the generator, what share was actually needed? **This is the waste measure.** |
| **Chunk precision** | Of the retrieved chunks, what share contains at least one needed record? |
| **Hit** | Was at least one needed record retrieved? (1 or 0) |
| **MRR** | How high is the first relevant chunk? (1st = 1.0, 2nd = 0.5, 3rd = 0.33) |
| **Context words** | How much text the generator would have to read: the cost of the retrieval. |

**Why there are two precisions.** Chunk precision counts a chunk as fully relevant as soon as it contains one needed record. A 200-word fixed-size chunk holding 1 needed record and 30 others scores 100% on chunk precision, which **hides exactly the waste this report needs to measure**. Record precision counts every record that reaches the generator: that chunk scores 1/31 = 3%. The two are almost equal for the record-based strategies (one record per chunk) and wildly different for fixed-size (finding 1).

**Why precision@k drops with k for every strategy, even a perfect one.** Precision@k has a ceiling set by the question, not by the retriever. A lookup needs 1 record, so precision@10 can be at most 1/10, even if the right record is ranked first. Across the 20 golden questions (which need 1 to 43 records, median 7), the best precision any retriever could reach is:

| k | 1 | 3 | 5 | 10 |
|---|---|---|---|---|
| Best possible precision (golden set average) | 1.00 | 0.85 | 0.75 | 0.60 |

So "precision is low at k=10" is partly arithmetic. **Precision at a fixed k can't be compared across questions, or used alone to decide**, which is why the decision metric below is defined differently.

**Two ways of cutting the ranking:**
- **Top k** (1, 3, 5, 10): the usual view, but **misleading across strategies here**. Ten fixed-size chunks are about 2,000 words, ten record chunks about 150.
- **Equal word budget** (250, 1,000, 2,000 words): each strategy's hybrid ranking is taken in rank order until the budget is full. Every strategy hands the generator the same amount of text, which is what the context window actually limits.

## Decision metric

**Primary: recall within a 1,000-word context budget (hybrid).** In plain terms: *if the LLM may read 1,000 words, what share of the information it needs fits in them?*

Why this one:
- **It already measures waste.** The budget is fixed, so every wasted word pushes a needed record out of the window. A strategy that retrieves big blocks of irrelevant text loses recall at equal budget. That's precision's concern expressed in the unit that matters downstream: context-window words.
- **It isn't distorted by the precision ceiling.** Record precision at a fixed budget gives the same ranking (the budget holds about 60 records for both record strategies) but shrinks every number toward 0, which makes it hard to read.
- **Recall is what later stages can't repair.** The reranker (Phase 6) reorders candidates, and a dynamic cutoff (see below) trims them. Neither can bring back a record that chunking and retrieval never surfaced.
- **1,000 words** is a realistic answer context: about 60 record chunks, roughly 1,300 tokens, far from any context limit. 250 and 2,000 words are reported to show the result doesn't depend on the exact budget.

**Secondary:**
- **Record precision**, as the waste check. It eliminates any strategy that only reaches its recall by flooding the context.
- **MRR / precision@1:** is the best chunk on top? This matters once a dynamic cutoff keeps only a few chunks, but the reranker exists to fix it.

**Scope:** reported over all 20 questions and per query type. The filter and aggregation questions are mostly beyond retrieval (findings 4 and 5), so the **lookup and multi-hop** columns carry the most weight for the questions retrieval will actually serve.

## Results

### Overview

| Strategy | Chunks | Index build | Search latency (p50) |
|---|---|---|---|
| Fixed-size | 54 | 5.9 s | 19.1 ms |
| Record-level | 1,369 | 11.4 s | 22.5 ms |
| Hierarchical | 1,369 | 15.1 s | 22.6 ms |

Built on CPU in the backend container. Latency doesn't separate the strategies.

### Hybrid, top k: precision and recall as more chunks are taken

| Strategy | k | Recall | Record precision | Chunk precision | MRR | Words |
|---|---|---|---|---|---|---|
| Fixed-size | 1 | 0.19 | 0.03 | 0.50 | 0.50 | 200 |
| Fixed-size | 3 | 0.25 | 0.02 | 0.32 | 0.60 | 596 |
| Fixed-size | 5 | 0.34 | 0.02 | 0.31 | 0.62 | 996 |
| Fixed-size | 10 | 0.54 | 0.02 | 0.28 | 0.64 | 1,996 |
| Record-level | 1 | 0.26 | 0.70 | 0.70 | 0.70 | 16 |
| Record-level | 3 | 0.31 | 0.35 | 0.35 | 0.72 | 44 |
| Record-level | 5 | 0.33 | 0.26 | 0.26 | 0.72 | 73 |
| Record-level | 10 | 0.40 | 0.20 | 0.20 | 0.72 | 146 |
| Hierarchical | 1 | 0.26 | 0.65 | 0.65 | 0.65 | 17 |
| Hierarchical | 3 | 0.31 | 0.35 | 0.35 | 0.68 | 51 |
| Hierarchical | 5 | 0.35 | 0.28 | 0.29 | 0.68 | 85 |
| Hierarchical | 10 | 0.40 | 0.19 | 0.22 | 0.69 | 174 |

### Hybrid, equal word budget: the decision table

Recall per query type, then recall, record precision, hit and MRR over all 20 questions. **Bold** = the decision metric.

| Strategy | Budget | Lookup | Filter | Aggregation | Multi-hop | All: recall | Record precision | Hit | MRR |
|---|---|---|---|---|---|---|---|---|---|
| Fixed-size | 250 words | 0.65 | 0.01 | 0.04 | 0.04 | 0.19 | 0.03 | 0.50 | 0.50 |
| Record-level | 250 words | 1.00 | 0.18 | 0.28 | 0.36 | 0.46 | 0.17 | 0.85 | 0.73 |
| Hierarchical | 250 words | 1.00 | 0.13 | 0.26 | 0.32 | 0.43 | 0.17 | 0.80 | 0.68 |
| Fixed-size | 1,000 words | 0.75 | 0.34 | 0.10 | 0.18 | **0.34** | 0.02 | 0.80 | 0.62 |
| Record-level | 1,000 words | 1.00 | 0.46 | 0.53 | 0.49 | **0.62** | 0.07 | 0.90 | 0.74 |
| Hierarchical | 1,000 words | 1.00 | 0.44 | 0.67 | 0.61 | **0.68** | 0.08 | 0.95 | 0.69 |
| Fixed-size | 2,000 words | 1.00 | 0.69 | 0.20 | 0.27 | 0.54 | 0.02 | 0.90 | 0.64 |
| Record-level | 2,000 words | 1.00 | 0.67 | 0.82 | 0.62 | 0.78 | 0.04 | 0.95 | 0.74 |
| Hierarchical | 2,000 words | 1.00 | 0.64 | 0.90 | 0.70 | 0.81 | 0.05 | 0.95 | 0.69 |

### Retrieval mode per query type (top 10: recall / MRR)

| Strategy | Query type | Hybrid | Dense | BM25 |
|---|---|---|---|---|
| Record-level | lookup | 1.00 / 1.00 | 1.00 / 0.80 | 1.00 / 1.00 |
| Record-level | filter | 0.12 / 0.40 | 0.07 / 0.30 | 0.18 / 0.10 |
| Record-level | aggregation | 0.20 / 0.62 | 0.18 / 0.60 | 0.30 / 0.60 |
| Record-level | multi-hop | 0.28 / 0.87 | 0.28 / 0.80 | 0.35 / 0.60 |
| Record-level | **all** | 0.40 / **0.72** | 0.38 / 0.62 | **0.46** / 0.57 |
| Hierarchical | lookup | 1.00 / 1.00 | 1.00 / 0.90 | 1.00 / 1.00 |
| Hierarchical | filter | 0.12 / 0.27 | 0.08 / 0.30 | 0.16 / 0.13 |
| Hierarchical | aggregation | 0.17 / 0.62 | 0.19 / 0.60 | 0.48 / 0.64 |
| Hierarchical | multi-hop | 0.30 / 0.87 | 0.32 / 0.90 | 0.27 / 0.67 |
| Hierarchical | **all** | 0.40 / **0.69** | 0.40 / 0.68 | **0.48** / 0.61 |

### Dynamic cutoff: could the number of chunks be chosen per question? (exploratory)

From `scripts/analyze_retrieval_cutoffs.py`. F1 combines record precision and recall into one number (high only when both are).

| | Record-level | Hierarchical |
|---|---|---|
| F1, best single k for all questions (k=1) | 0.30 | 0.30 |
| F1 at k=5 / k=10 | 0.22 / 0.22 | 0.24 / 0.20 |
| **F1, best k chosen per question (oracle)** | **0.47** | **0.48** |
| Dense cosine, relevant chunks in top 20: mean (10th-90th pct.) | 0.715 (0.636-0.778) | 0.684 (0.582-0.765) |
| Dense cosine, irrelevant chunks in top 20: mean (10th-90th pct.) | 0.679 (0.603-0.735) | 0.684 (0.606-0.733) |
| Cosine threshold 0.75 keeps... | 25% of relevant, 8% of irrelevant | 15% of relevant, 8% of irrelevant |

## Findings

1. **Fixed-size wastes about 97% of what it retrieves.** Its record precision is 0.02 to 0.03 at every k and every budget: of about 30 records in each 200-word chunk, about 1 is needed. Its chunk precision (0.28 to 0.50) hides this completely. This confirms the manual reading of the retrieved text. Its apparent top-k advantage (recall@10 0.54 against 0.40) comes only from reading 13 times more text. At equal budget it comes last everywhere (0.34 against 0.62 and 0.68 at 1,000 words), and many of its ✅ marks are coincidental, like a chunk that happens to contain an expected product among six others (q006 in the retrievals file).
2. **Record-level and hierarchical waste the same amount.** Record precision is 0.07 against 0.08 at 1,000 words, and 0.35 against 0.35 at k=3. Precision doesn't separate them; recall and ranking do:
   - Hierarchical covers more of the needed records within the budget: 0.68 against 0.62 at 1,000 words, 0.81 against 0.78 at 2,000. The gain comes from **multi-hop (0.61 against 0.49)** and **aggregation (0.67 against 0.53)**, as its design predicts: line-item chunks carry the order's customer and date, so "what did Lori Clay order" or "Warner sticky notes sold" can match a line item directly.
   - Record-level puts the best chunk on top more often: precision@1 and MRR 0.70/0.72 against 0.65/0.69, and it wins at the tightest budget (250 words).
   - With 5 questions per type, one question moves a type's score by up to 0.2, and the overall gaps are 1 to 2 questions' worth. **The margin is real but small**, to be re-checked on the full golden set (Phase 9).
3. **Lookups are solved.** Both record strategies retrieve the needed record for all 5 lookups, ranked first by hybrid and BM25 (recall 1.00, MRR 1.00 at top 10).
4. **Filter questions on numbers or dates can't be answered by retrieval.** q006 ("running low": stock below threshold), q007 (shipped, not delivered), q008 (due before a date) get **0 recall for both record strategies at top 10**. Neither embeddings nor BM25 evaluate conditions like `quantity_in_stock < reorder_threshold`: to an embedding, "3 in stock, threshold 20" and "250 in stock, threshold 30" mean nearly the same thing, and the Phase 4 smoke test showed it ranking an *order* above the low-stock chair. **Design consequence for the agent (Phase 7):** a structured filter tool over the record fields, not semantic search. *Superseded 2026-11-20: the owner chose to keep this inside retrieval, with metadata filtering on the chunks (ARCHITECTURE.md §4d, technique 1).*
5. **Large aggregations don't fit in any top k.** q015 needs 43 invoices, q010 18 orders. These are aggregation-tool questions (filter, then count or sum), not retrieval questions. *Superseded 2026-11-20: served by complete filtered retrieval plus a generic calculator (ARCHITECTURE.md §4d, technique 2).*
6. **Hybrid gives the best ordering; BM25 the best raw recall.**
   - Hybrid has the highest MRR (0.72 against 0.62 dense and 0.57 BM25 for record-level).
   - BM25 alone has the highest recall@10 (0.46 and 0.48), driven by **aggregation**: names and products ("Elizabeth Riggs", "Warner") are exact rare terms, BM25's strength. RRF lets some dense-only candidates push those BM25 finds out of the top 10.
   - No mode wins every query type. Hybrid is never far from the best, which is why it's the default.
7. **Chroma's default HNSW settings made results non-reproducible. Fixed.** HNSW is an approximate search. With the defaults, 2 of 20 questions got a different dense ranking on each rebuild (record-level recall@10 0.402 one run, 0.386 the next). `ChromaStore` now uses `search_ef` 500, `construction_ef` 500 and a single-threaded build: rankings are identical across rebuilds and equal to exact brute-force search (20 of 20).
8. **A per-question cutoff could gain a lot, but not with raw similarity scores.**
   - Choosing the best k per question would raise F1 from 0.30 to about 0.47: a 57% gain over the best fixed k. The idea is worth building.
   - Dense cosine scores of relevant and irrelevant chunks overlap almost entirely (hierarchical: both average 0.684). A threshold that keeps most relevant chunks keeps most irrelevant ones too.
   - RRF scores are no better as a signal: they depend only on rank (the top chunk scores about 1/61 whatever its relevance).
   - So the cutoff needs a better relevance score. That's the cross-encoder reranker (Phase 6), which reads the question and the chunk together, plus the query type the agent identifies (Phase 7).
9. **Issue #3 shows up in the numbers.** In q019 ("Shawn Arroyo's latest order... how much is the invoice?"), both record strategies retrieve the right order first but never the invoice, because invoice chunks don't name the customer. Multi-hop agent retrieval (Phase 7) or resolving the customer in the invoice template would fix it. That's still an open design decision. *Seen end to end on 2026-12-08:* with generation wired to Gemini, q017 ("which customer is the $12,636.26 invoice for") retrieves INV-0059 but neither ORD-0069's customer nor CUST-0033, and the answer correctly says the evidence doesn't contain the customer. Track D's multi-hop retrieval (ARCHITECTURE.md §4d, technique 3) is the planned fix.

## Retrieval modes, explained

- **BM25 (sparse, keyword).** It scores a chunk by the query words it contains, weighting rare words more ("INV-0057" appears in 1 chunk, so it's decisive; "invoice" appears in 264, so it barely counts). It's called *sparse* because each text is represented by the few words it contains, out of the whole vocabulary. **Strengths:** exact IDs, names, brands, amounts. **Blind spots:** synonyms and paraphrases ("client" doesn't match "customer"), and any condition on numbers.
- **Dense (embeddings).** An embedding model turns every chunk and the query into a vector of 384 numbers that encodes meaning. Chunks whose vectors point the same way as the query's are retrieved (cosine similarity). It's called *dense* because every one of the 384 numbers carries information. **Strengths:** meaning without shared words ("a client in Scandinavia" finds the Norway customer). **Blind spots:** exact identifiers (INV-0057 and INV-0058 look nearly identical) and numeric conditions (numbers are read as words).
- **Hybrid (RRF).** It runs both and merges the two rankings by position: each chunk gets 1/(60 + rank) from each list, summed. A chunk ranked well by both wins. Ranks are used instead of raw scores because cosine and BM25 scores aren't on comparable scales. **Effect here:** the best ordering of the three (finding 6), at the cost of sometimes diluting a strong BM25-only find.

## Implications for later phases

- **Dynamic cutoff (Phase 6, with the reranker):** retrieve a generous candidate pool (for example, the top 50 hybrid results within a word budget), score every candidate with the cross-encoder, then keep chunks above a score threshold or before the largest score drop, with a hard word cap as a safety net. Benchmarked against fixed k with the same F1 and budget metrics, and the oracle F1 (0.47) as the ceiling to approach.
- **Routing by query type (Phase 7, the agent):** the agent already plans to choose between tools (ARCHITECTURE.md §2). The data says what the tools should be. *Superseded 2026-11-20: the agent's tools are retrieval tools (metadata filters, complete filtered retrieval, ID hops, a calculator; ARCHITECTURE.md §4d). The structured tools below were built as track B and kept as the exact-answer reference for evaluations.*
  - **Retrieval tool** (hybrid) for lookups, descriptions and the entry point of multi-hop questions.
  - **Structured filter tool** for conditions on numbers, dates and statuses (findings 4 and 5).
  - **Aggregation tool** for counts and sums over the filtered records.
  - The query type can also set the cutoff: a lookup needs 1 to 3 chunks, a multi-hop question several.
- **Retrieval mode per query (dense, BM25 or hybrid, chosen by the agent):** possible, and it can be benchmarked as an ablation. The data shows limited upside, though. Hybrid is close to the best mode on lookup and multi-hop. The one place BM25 clearly wins, aggregation, is better served by the aggregation tool than by any retrieval mode. And each routing decision is an extra LLM call that can be wrong. **Default: hybrid as the single retrieval tool.** Revisit with an ablation in Phase 7 if the agent's numbers show a gap a mode switch would close.

## Caveats

- **Fixed-size changes two variables** (implementation note 1): the boundaries and the text format (raw Pydantic dumps). Its loss can't be attributed to boundaries alone. The decision doesn't depend on that (it loses at every budget), but a "templated text cut every 200 words" variant would isolate the boundary effect.
- **Words, not tokens** (note 2): budgets and chunk sizes are whitespace words.
- **Sequential ablation:** the chosen strategy is the best *given* `bge-small-en-v1.5` and no reranker. That's not proven optimal under every embedding model and reranker (DevRoadmap Phase 4 advice). Phase 5 re-indexes only the winner.
- **20 questions:** differences under about 0.05 overall, or 0.2 within a query type, are within one question's worth of noise.
- **Hierarchical line-item chunks cover two records** (the line item and its order), so they can count for both in recall. That's legitimate (the chunk does state the order's customer and date), but it's part of why hierarchical's recall is higher.
- **ID-based metrics** measure whether the right records were retrieved, not whether an answer would be correct. Answer quality comes in Phase 9.
- **The dynamic-cutoff analysis is exploratory:** the oracle uses the golden answers to pick k, so it's a ceiling, not an achievable result.

## Possible future ablation: overlap on fixed-size chunking

`fixed_size_chunk()` (`src/erp_rag/ingestion/chunking.py`) deliberately has no overlap between chunks — kept maximally naive so the baseline/strawman comparison against the other strategies is as unambiguous as possible (no record-awareness of any kind). Overlapping chunks (consecutive chunks sharing some words at their boundary) is a well-known, still-fully-naive refinement real systems commonly use (e.g. LangChain's default text splitter ships with overlap) to soften the "context lost at a hard boundary" problem, without needing any record structure awareness.

Worth trying as a follow-up *if* record-level chunking (or the others) doesn't win by much — would tell us whether a cheap, structure-agnostic fix closes most of the gap, or whether genuinely respecting record boundaries is what actually matters. Not implemented now, on purpose — see DevRoadmap.md Phase 2 discussion.

## Decision

**Decided: hierarchical chunking** (project owner, 2026-11-20), with recall within a 1,000-word budget as the decision metric.

**Rationale:**
1. **Fixed-size is eliminated on waste.** About 97% of what it retrieves isn't needed (record precision 0.02 to 0.03), and it comes last on the decision metric (0.34 recall at 1,000 words against 0.62 and 0.68).
2. **Record-level and hierarchical tie on waste** (record precision 0.07 against 0.08 at 1,000 words), so precision can't choose between them.
3. **Hierarchical wins the decision metric:** 0.68 against 0.62 recall at 1,000 words, and 0.81 against 0.78 at 2,000. The gain is on multi-hop, the hardest question type retrieval will keep serving (0.61 against 0.49).
4. **Record-level's advantage is ranking** (precision@1 0.70 against 0.65, MRR 0.72 against 0.69). Ranking is exactly what the Phase 6 reranker exists to fix, while a missing record can't be recovered downstream.
5. **The margin is 1 to 2 questions**, so this decision is re-checked when the golden set grows (Phase 9). Switching is a config change: the strategy is selected by name.
