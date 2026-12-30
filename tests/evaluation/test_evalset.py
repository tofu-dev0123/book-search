from book_search.evaluation import evalset


def test_qrels_round_trip_in_trec_format_sorted_by_query_and_isbn(tmp_path):
    path = tmp_path / "qrels.tsv"
    scores = {("q2", "9780000000002"): 1, ("q1", "9780000000003"): 0, ("q1", "9780000000001"): 3}

    evalset.write_qrels(path, scores)

    assert path.read_text(encoding="utf-8") == (
        "q1\t0\t9780000000001\t3\nq1\t0\t9780000000003\t0\nq2\t0\t9780000000002\t1\n"
    )
    assert evalset.read_qrels(path) == scores


def test_run_round_trip_in_trec_format(tmp_path):
    path = tmp_path / "runs" / "base.tsv"
    run = {"q2": [("9780000000003", 1.5)], "q1": [("9780000000001", 9.25), ("9780000000002", 4.0)]}

    evalset.write_run(path, run, "base")

    assert path.read_text(encoding="utf-8") == (
        "q1\tQ0\t9780000000001\t1\t9.25\tbase\n"
        "q1\tQ0\t9780000000002\t2\t4.0\tbase\n"
        "q2\tQ0\t9780000000003\t1\t1.5\tbase\n"
    )
    assert evalset.read_run(path) == {"q1": ["9780000000001", "9780000000002"], "q2": ["9780000000003"]}


def test_read_run_orders_by_rank_column(tmp_path):
    path = tmp_path / "run.tsv"
    path.write_text("q1 Q0 B 2 1.0 x\nq1 Q0 A 1 1.0 x\nq1 Q0 C 10 0.5 x\n", encoding="utf-8")

    assert evalset.read_run(path) == {"q1": ["A", "B", "C"]}


def test_read_pool_returns_query_and_isbn(tmp_path):
    path = tmp_path / "pool.tsv"
    path.write_text("q1\t9780000000001\tcurrent,target\nq1\t9780000000002\tweighted\n", encoding="utf-8")

    assert evalset.read_pool(path) == [("q1", "9780000000001"), ("q1", "9780000000002")]


def test_read_pool_sources_splits_sources(tmp_path):
    path = tmp_path / "pool.tsv"
    path.write_text("q1\t1\tcurrent,target\nq1\t2\tweighted\nq2\t1\tcurrent\n", encoding="utf-8")

    assert evalset.read_pool_sources(path) == {
        "q1": {"1": ["current", "target"], "2": ["weighted"]},
        "q2": {"1": ["current"]},
    }
