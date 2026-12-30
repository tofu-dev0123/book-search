import pytest

from book_search.evaluation import compare


def rows(values: list[tuple[str, str, float]]) -> list[dict]:
    return [{"id": qid, "type": type_, "query": qid, "ndcg": ndcg, "judged": 1.0} for qid, type_, ndcg in values]


BASE = rows([("q1", "title", 0.5), ("q2", "title", 0.8), ("q3", "topic", 0.4), ("q4", "topic", 0.6)])
CANDIDATE = rows([("q1", "title", 0.7), ("q2", "title", 0.8), ("q3", "topic", 0.1), ("q4", "topic", 0.9)])


def test_compare_returns_delta_and_counts():
    result = compare.compare(BASE, CANDIDATE)

    assert result["base"] == pytest.approx(0.575)
    assert result["candidate"] == pytest.approx(0.625)
    assert result["delta"] == pytest.approx(0.05)
    assert (result["up"], result["down"], result["same"]) == (2, 1, 1)


def test_compare_returns_delta_by_type_in_type_order():
    by_type = compare.compare(BASE, CANDIDATE)["by_type"]

    assert [(t["type"], t["count"]) for t in by_type] == [("title", 2), ("topic", 2)]
    assert by_type[0]["delta"] == pytest.approx(0.1)
    assert by_type[1]["delta"] == pytest.approx(0.0)


def test_compare_same_runs_is_zero_delta_and_p_one():
    result = compare.compare(BASE, BASE)

    assert result["delta"] == 0
    assert (result["up"], result["down"], result["same"]) == (0, 0, 4)
    assert result["p_value"] == 1.0


def test_compare_raises_when_queries_differ():
    with pytest.raises(ValueError):
        compare.compare(BASE, BASE[:3])


def test_permutation_p_value_is_fixed_by_seed():
    # シード 0・10,000回で出る値。シードの固定が崩れると変わる
    diffs = [0.2, 0.0, -0.3, 0.3, 0.1, -0.05]

    assert compare.permutation_p_value(diffs) == 7556 / 10001


def test_permutation_p_value_matches_exact_test_for_small_input():
    # 4件なら符号の入れ替えは16通りで、|平均| が観測以上になるのは全部が正・全部が負の2通り（p = 0.125）。
    # 無作為の並べ替えはその近くになる
    diffs = [0.1, 0.2, 0.3, 0.4]

    assert compare.permutation_p_value(diffs) == pytest.approx(0.125, abs=0.02)


def test_permutation_p_value_is_small_when_all_queries_improve():
    assert compare.permutation_p_value([0.1] * 20) < 0.001
