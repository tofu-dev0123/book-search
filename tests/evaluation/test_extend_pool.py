import pytest

from book_search.evaluation import extend_pool, pool

POOL = {"q1": {"a": ["current"], "b": ["current"]}}
QRELS = {("q1", "a"): 3}


def test_add_run_adds_unjudged_pairs_with_run_name():
    run = {"q1": ["a", "c"], "q2": ["d"]}

    extended, added = extend_pool.add_run(POOL, run, QRELS, "cand")

    assert extended == {"q1": {"a": ["current"], "b": ["current"], "c": ["cand"]}, "q2": {"d": ["cand"]}}
    assert added == 2


def test_add_run_does_not_label_judged_pairs():
    extended, added = extend_pool.add_run(POOL, {"q1": ["a"]}, QRELS, "cand")

    assert extended["q1"]["a"] == ["current"]
    assert added == 0


def test_add_run_labels_unjudged_pair_already_in_pool_without_new_row():
    extended, added = extend_pool.add_run(POOL, {"q1": ["b"]}, QRELS, "cand")

    assert extended["q1"] == {"a": ["current"], "b": ["current", "cand"]}
    assert added == 0


def test_add_run_twice_does_not_duplicate():
    run = {"q1": ["c"]}
    once, _ = extend_pool.add_run(POOL, run, QRELS, "cand")

    twice, added = extend_pool.add_run(once, run, QRELS, "cand")

    assert twice == once
    assert added == 0
    assert pool.to_lines(twice) == ["q1\ta\tcurrent\n", "q1\tb\tcurrent\n", "q1\tc\tcand\n"]


def test_add_run_takes_only_top_k():
    run = {"q1": [f"x{i:02d}" for i in range(12)]}

    extended, added = extend_pool.add_run({}, run, {}, "cand")

    assert added == 10
    assert "x10" not in extended["q1"]


def test_add_run_does_not_change_given_pool():
    extend_pool.add_run(POOL, {"q1": ["b", "c"]}, QRELS, "cand")

    assert POOL == {"q1": {"a": ["current"], "b": ["current"]}}


def test_check_run_name_accepts_saved_run_name():
    extend_pool.check_run_name("stage2-cross_fields.v1")


@pytest.mark.parametrize("name", ["a,b", "a b", "名前", ""])
def test_check_run_name_rejects_separators_and_other_characters(name):
    with pytest.raises(ValueError):
        extend_pool.check_run_name(name)


@pytest.mark.parametrize("name", ["current", "weighted", "most_fields", "paraphrase", "target", "edition"])
def test_check_run_name_rejects_pool_source_names(name):
    with pytest.raises(ValueError, match="集め方"):
        extend_pool.check_run_name(name)
