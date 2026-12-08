"""Ask one question end to end: hybrid retrieval as evidence, then a grounded answer.

    docker compose run --rm backend python scripts/ask.py "What's Elizabeth Riggs's email address?"

A manual smoke test, not the agent: lookups and simple multi-hop questions only.
Filter and aggregation questions come with track D's filtered retrieval.
Uses the provider named by ERP_RAG_LLM_PROVIDER (Gemini by default), so it needs that
provider's key in this folder's .env (GOOGLE_API_KEY for Gemini).
"""

import argparse
import sys
from datetime import date

from erp_rag.agent.pipeline import Answer
from erp_rag.corpus.schema import CORPUS_REFERENCE_DATE
from erp_rag.generation.answer import generate_answer
from erp_rag.generation.llm import (
    LLM_PROVIDERS,
    LLMProvider,
    MissingAPIKeyError,
    ProviderError,
    get_provider,
)
from erp_rag.generation.prompts import Evidence, evidence_from_chunks

STRATEGY = "hierarchical"  # the chunking benchmark's choice (eval/reports/chunking_benchmark.md)
TOP_K = 10


def answer_or_exit(
    question: str, evidence: list[Evidence], as_of: date, provider: LLMProvider
) -> Answer:
    """Generate the answer, or exit with one clear line when the provider fails
    (e.g. a 504 from an overloaded free-tier model) instead of a traceback."""
    try:
        return generate_answer(question, evidence, None, as_of, provider)
    except ProviderError as error:
        sys.exit(f"Can't answer: {error}. Try again later, or pick another model or provider.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("question")
    parser.add_argument("--provider", choices=list(LLM_PROVIDERS), default=None)
    parser.add_argument("--as-of", type=date.fromisoformat, default=CORPUS_REFERENCE_DATE)
    parser.add_argument("--show-evidence", action="store_true")
    args = parser.parse_args()

    # Fail on a missing key before the slow part (loading the embedder, indexing).
    try:
        provider = get_provider(args.provider)
    except MissingAPIKeyError as error:
        sys.exit(f"Can't answer: {error}")

    # Imported after the key check: these load PyTorch and the embedding model.
    from erp_rag.indexing.embeddings import Embedder
    from erp_rag.ingestion.loaders import load_chunks
    from erp_rag.retrieval.hybrid_retriever import build_hybrid_index, hybrid_search

    index = build_hybrid_index(load_chunks(STRATEGY), Embedder(), f"chunks_{STRATEGY}")
    evidence = evidence_from_chunks(hybrid_search(index, args.question, top_k=TOP_K))
    if args.show_evidence:
        for item in evidence:
            print(f"- {', '.join(item.source_ids)}: {item.text[:120]}")
        print()

    answer = answer_or_exit(args.question, evidence, args.as_of, provider)
    print(f"Provider: {provider.name} ({provider.model})")
    print(f"Q: {args.question}")
    print(f"A: {answer.text}")
    print(f"Sources: {', '.join(answer.source_ids) or '(none)'}")
    print(f"Needs clarification: {answer.needs_clarification}")


if __name__ == "__main__":
    main()
