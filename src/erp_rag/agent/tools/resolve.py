"""Lookups: records by ID, and customers or products by (partial) name.

Name resolution never picks a winner among several matches: it returns every
candidate, so the agent can apply the clarify-first rule (ARCHITECTURE.md §4c)
when a name like "Lee" or "aluminum rods" fits more than one record.
"""

import re

from erp_rag.agent.tools.result import ToolResult, matched
from erp_rag.agent.tools.store import ErpStore

# Connecting words a user puts between a product and its brand ("notes by Warner").
_STOPWORDS = {"a", "an", "and", "the", "by", "from", "of"}


def get_records(store: ErpStore, ids: list[str]) -> ToolResult:
    """Fetch records by their IDs (e.g. INV-0057, CUST-0015, PROD-0040); unknown IDs are skipped."""
    found = [record for i in ids if (record := store.get(i.strip().upper())) is not None]
    return matched(found)


def find_customers(store: ErpStore, name: str) -> ToolResult:
    """Find customers by full or partial name; returns all candidates when several match."""
    customers = list(store.customers.values())
    return matched(_match_by_words(name, customers, lambda c: c.name))


def find_products(store: ErpStore, query: str) -> ToolResult:
    """Find products by name and/or brand words, e.g. "Warner sticky notes"; returns all candidates."""
    products = list(store.products.values())
    return matched(_match_by_words(query, products, lambda p: f"{p.name} {p.brand}"))


def _match_by_words(query: str, candidates: list, text_of) -> list:
    """Candidates whose text contains every query word, else every query word as a prefix.

    Whole words first, so "Lee" doesn't match "Leeann"; the prefix pass only runs
    when nothing matched whole, so a truncated name ("Eliz Riggs") still resolves.
    """
    wanted = [w for w in _words(query) if w not in _STOPWORDS]
    if not wanted:
        return []
    texts = [(candidate, _words(text_of(candidate))) for candidate in candidates]

    whole = [c for c, words in texts if all(w in words for w in wanted)]
    if whole:
        return whole
    return [c for c, words in texts if all(any(x.startswith(w) for x in words) for w in wanted)]


def _words(text: str) -> list[str]:
    # Lowercase alphanumeric words, plural "s" folded so "rods" finds "Rod".
    return [_singular(w) for w in re.findall(r"[a-z0-9]+", text.lower())]


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word
