"""Sparse keyword index: BM25 via rank_bm25 (ARCHITECTURE.md §2).

BM25 is the half of hybrid search that catches exact, rare terms (INV-0057,
PROD-0040, brand names), which embeddings blur together. It runs in-process
and is rebuilt from the chunk list, which is cheap at this corpus size.
"""

import re

from rank_bm25 import BM25Okapi

# Lowercased alphanumeric runs, keeping internal hyphens and dots, so record IDs
# ("inv-0057") and decimals ("1214.51") survive as single tokens.
_TOKEN = re.compile(r"[a-z0-9]+(?:[-.][a-z0-9]+)*")


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class BM25Index:
    """Holds the fitted BM25 statistics and the chunk IDs they belong to."""

    def __init__(self, chunk_ids: list[str], texts: list[str]):
        self._chunk_ids = chunk_ids
        self._bm25 = BM25Okapi([tokenize(text) for text in texts])

    def search(self, query: str, k: int) -> list[str]:
        """Top-k chunk IDs by BM25 score; chunks sharing no term with the query
        are left out rather than padded in at score 0."""
        scores = self._bm25.get_scores(tokenize(query))
        ranked = sorted(range(len(scores)), key=lambda i: (-scores[i], i))
        return [self._chunk_ids[i] for i in ranked[:k] if scores[i] > 0]
