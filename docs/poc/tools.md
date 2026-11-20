# Track B: structured tools

Read [README.md](README.md) (rules and contract) first.

## Goal

The questions retrieval can't serve (see `eval/reports/chunking_benchmark.md`, findings 4 and 5): conditions on numbers, dates and statuses ("running low", "due before", "cancelled since"), and counts and sums over many records. Build them as **deterministic tools over the typed records** that the LangGraph agent (track D) will call. No LLM in this track.

## Build: `src/erp_rag/agent/tools/`

- Plain functions over `load_records()` output (or a small index built from it once). Each returns the matching records and their IDs, so the generator can cite them. Plain functions, unless a class genuinely holds state.
- Cover what the golden questions need (`eval/golden_dataset/qa_pairs.jsonl`, q006 to q020, plus the lookups):
  - **Name resolution:** customer by full or partial name, and product by name and/or brand ("Warner sticky notes", "Adams-Clark mechanical keyboard"). It returns **all** candidates when ambiguous ("Lee" in q013, "aluminum rods" in q004), so the agent can apply the clarify-first rule.
  - **Filters:**
    - products: low stock (stock below the reorder threshold), category, price range;
    - orders: status, date range, customer;
    - invoices: status, due-date range, payment-date range, customer (through the order), amount.
  - **Aggregations:** count and sum over filtered records (orders per customer and how many cancelled, overdue total per customer, units sold of a product, payments collected in a date range).
  - **Joins** for multi-hop: invoice to order to customer, order to line items to products, and a customer's latest order.
- Dates: every "now"-relative tool takes `as_of: date = CORPUS_REFERENCE_DATE`, never the real clock (CLAUDE.md).
- Each tool should be easy to expose to an LLM later: typed arguments, a clear one-line docstring per tool, JSON-serializable results. A small registry (name to function) helps track D.

## Tests (`tests/agent/tools/`)

- **Golden equivalence (the key test):** for q006 to q020, compose the tools to reach the answer, and assert it equals what the existing verifiers in `tests/eval/test_golden_answers.py` compute: the same records or IDs and the same totals. Read those verifiers as the reference, but **don't edit that file**: import from it, or replicate the expected values through the corpus fixture.
- Unit tests on small invented records (like the chunking tests): boundary dates, an empty result, an ambiguous name returning several candidates, an unknown name returning none.
- No network, no model: these tests are fast.

## Done when

All tests pass in Docker, ruff is clean, and every filter, aggregation and multi-hop golden question can be answered by tool calls alone. List in the PR which tool sequence answers each question: that list is the agent's design input for track D.
