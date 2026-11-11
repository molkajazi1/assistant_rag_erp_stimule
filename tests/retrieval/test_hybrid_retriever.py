import pytest

from erp_rag.retrieval.hybrid_retriever import RRF_K, rrf_fuse


def test_rrf_matches_hand_computed_scores():
    """A is 1st dense / 5th sparse, B is 2nd / 1st, C only appears 2nd in sparse."""
    dense = ["A", "B", "X", "Y"]
    sparse = ["B", "C", "Y", "Z", "A"]

    fused = dict(rrf_fuse([dense, sparse]))

    assert fused["A"] == pytest.approx(1 / 61 + 1 / 65)
    assert fused["B"] == pytest.approx(1 / 62 + 1 / 61)
    assert fused["C"] == pytest.approx(1 / 62)


def test_rrf_ranks_items_both_retrievers_agree_on_first():
    """B is never first, but 2nd in both lists (2/62) beats A and D, each 1st in only
    one list (1/61). Agreement between the two retrievers outweighs a single top rank."""
    order = [item for item, _ in rrf_fuse([["A", "B", "C"], ["D", "B", "E"]])]

    assert order[0] == "B"


def test_rrf_keeps_items_found_by_only_one_retriever():
    order = [item for item, _ in rrf_fuse([["A"], ["B"]])]

    assert set(order) == {"A", "B"}


def test_rrf_breaks_ties_by_id_so_output_is_deterministic():
    assert rrf_fuse([["B"], ["A"]]) == [("A", 1 / (RRF_K + 1)), ("B", 1 / (RRF_K + 1))]


def test_rrf_of_no_rankings_is_empty():
    assert rrf_fuse([]) == []
