import pytest

from book_search.evaluation import metrics

# 理想の並びは 3, 2, 1, 0。IDCG = 3/log2(2) + 2/log2(3) + 1/log2(4) + 0 = 3 + 1.26186 + 0.5 = 4.76186
JUDGMENTS = {"a": 3, "b": 2, "c": 1, "d": 0}


def test_ndcg_at_k_is_one_for_ideal_ranking():
    assert metrics.ndcg_at_k(["a", "b", "c", "d"], JUDGMENTS) == pytest.approx(1.0)


def test_ndcg_at_k_for_reversed_ranking():
    # DCG = 0/log2(2) + 1/log2(3) + 2/log2(4) + 3/log2(5) = 0 + 0.63093 + 1 + 1.29203 = 2.92296
    assert metrics.ndcg_at_k(["d", "c", "b", "a"], JUDGMENTS) == pytest.approx(2.92296 / 4.76186, abs=1e-5)


def test_ndcg_at_k_counts_unjudged_book_as_zero():
    # DCG = 0（未判定の x）+ 3/log2(3) = 1.89279
    assert metrics.ndcg_at_k(["x", "a"], JUDGMENTS) == pytest.approx(1.89279 / 4.76186, abs=1e-5)


def test_ndcg_at_k_with_fewer_results_than_k_uses_ideal_from_all_judgments():
    # 1件だけ返っても、理想の並びは判定済みの全件から作る。DCG = 3
    assert metrics.ndcg_at_k(["a"], JUDGMENTS) == pytest.approx(3 / 4.76186, abs=1e-5)


def test_ndcg_at_k_cuts_ranking_and_ideal_at_k():
    # k=1: 1位だけを見る。理想は 3、検索は 2
    assert metrics.ndcg_at_k(["b", "a"], JUDGMENTS, k=1) == pytest.approx(2 / 3)


def test_ndcg_at_k_is_zero_for_empty_ranking():
    assert metrics.ndcg_at_k([], JUDGMENTS) == 0


@pytest.mark.parametrize("judgments", [{}, {"a": 0, "b": 0}])
def test_ndcg_at_k_raises_without_relevant_book(judgments):
    with pytest.raises(ValueError):
        metrics.ndcg_at_k(["a", "b"], judgments)


def test_judged_at_k_is_share_of_judged_books_in_results():
    # 判定済みは点数 0 の d も含む。x・y は未判定
    assert metrics.judged_at_k(["a", "x", "d", "y"], JUDGMENTS) == 0.5


def test_judged_at_k_looks_only_at_top_k():
    assert metrics.judged_at_k(["a", "b", "x"], JUDGMENTS, k=2) == 1.0


def test_judged_at_k_is_one_for_empty_ranking():
    assert metrics.judged_at_k([], JUDGMENTS) == 1.0
