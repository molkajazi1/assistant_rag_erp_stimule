from erp_rag.indexing.sparse_index import BM25Index, tokenize

TEXTS = {
    "INV-0057": "Invoice INV-0057 for order ORD-0067, amount $2412.70, status pending.",
    "INV-0058": "Invoice INV-0058 for order ORD-0068, amount $990.10, status paid.",
    "PROD-0040": "Product PROD-0040: Sticky Notes by Warner, Carr and Archer, 4 in stock.",
    "CUST-0001": "Customer CUST-0001: Alice Smith, located in Springfield.",
}


def index() -> BM25Index:
    return BM25Index(list(TEXTS), list(TEXTS.values()))


def test_tokenize_keeps_record_ids_and_decimals_whole():
    tokens = tokenize("Status of INV-0057? It was $2412.70.")

    assert "inv-0057" in tokens
    assert "2412.70" in tokens


def test_tokenize_lowercases_and_drops_punctuation():
    assert tokenize("Warner, Carr and Archer!") == ["warner", "carr", "and", "archer"]


def test_exact_id_ranks_its_own_chunk_first():
    """The case BM25 is in the hybrid for: near-identical IDs must not be confused."""
    assert index().search("What is the status of INV-0057?", k=2)[0] == "INV-0057"


def test_rare_brand_word_finds_the_product():
    assert index().search("warner sticky notes", k=1) == ["PROD-0040"]


def test_chunks_sharing_no_term_are_left_out():
    assert index().search("zzz qqq", k=3) == []


def test_k_limits_the_number_of_results():
    # Both invoices match; k=1 keeps only the best one. (Words found in exactly half
    # of this 4-document index get a BM25 IDF of 0, so the query uses rare IDs.)
    assert index().search("INV-0057 or INV-0058", k=2) != []
    assert len(index().search("INV-0057 or INV-0058", k=1)) == 1
