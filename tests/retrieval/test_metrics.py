import pytest

from erp_rag.ingestion.chunking import Chunk
from erp_rag.retrieval.metrics import mean_scores, score_retrieval, take_word_budget


def chunk(*source_ids: str, words: int = 3) -> Chunk:
    return Chunk(text=" ".join(["w"] * words), source_ids=list(source_ids), strategy="test")


def test_perfect_retrieval_scores_one_everywhere():
    scores = score_retrieval([chunk("INV-0001"), chunk("ORD-0001")], {"INV-0001", "ORD-0001"})

    assert (scores.recall, scores.hit, scores.reciprocal_rank, scores.chunk_precision) == (
        1,
        1,
        1,
        1,
    )
    assert scores.record_precision == 1


def test_reciprocal_rank_uses_the_first_relevant_chunk():
    scores = score_retrieval([chunk("X"), chunk("Y"), chunk("INV-0001")], {"INV-0001"})

    assert scores.reciprocal_rank == pytest.approx(1 / 3)
    assert scores.chunk_precision == pytest.approx(1 / 3)


def test_recall_counts_expected_records_covered_not_chunks():
    """A multi-record chunk covers several expected records at once."""
    scores = score_retrieval([chunk("A", "B", "Z")], {"A", "B", "C", "D"})

    assert scores.recall == pytest.approx(0.5)
    assert scores.chunk_precision == 1.0


def test_record_precision_counts_the_waste_inside_a_big_chunk():
    """One chunk, 1 needed record out of 4: chunk precision says 1.0, record says 0.25."""
    scores = score_retrieval([chunk("A", "X", "Y", "Z")], {"A"})

    assert scores.chunk_precision == 1.0
    assert scores.record_precision == pytest.approx(0.25)


def test_nothing_relevant_scores_zero():
    scores = score_retrieval([chunk("X")], {"A"})

    assert (scores.recall, scores.hit, scores.reciprocal_rank, scores.chunk_precision) == (
        0,
        0,
        0,
        0,
    )


def test_empty_retrieval_is_zero_not_an_error():
    scores = score_retrieval([], {"A"})

    assert (scores.recall, scores.chunk_precision, scores.context_words) == (0, 0, 0)


def test_context_words_measure_how_much_text_is_handed_on():
    assert score_retrieval([chunk("A", words=5), chunk("B", words=7)], {"A"}).context_words == 12


def test_mean_scores_averages_each_metric():
    means = mean_scores([score_retrieval([chunk("A")], {"A"}), score_retrieval([], {"A"})])

    assert means["recall"] == 0.5
    assert means["hit"] == 0.5


def test_word_budget_keeps_best_ranked_chunks_that_fit():
    ranked = [chunk("A", words=100), chunk("B", words=100), chunk("C", words=100)]

    assert [c.source_ids for c in take_word_budget(ranked, 250)] == [["A"], ["B"]]


def test_word_budget_stops_at_first_chunk_that_does_not_fit():
    """A small chunk ranked after an oversized one isn't pulled forward."""
    ranked = [chunk("A", words=100), chunk("B", words=300), chunk("C", words=10)]

    assert [c.source_ids for c in take_word_budget(ranked, 250)] == [["A"]]
