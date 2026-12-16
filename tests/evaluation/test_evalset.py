from book_search.evaluation import evalset


def test_qrels_round_trip_in_trec_format_sorted_by_query_and_isbn(tmp_path):
    path = tmp_path / "qrels.tsv"
    scores = {("q2", "9780000000002"): 1, ("q1", "9780000000003"): 0, ("q1", "9780000000001"): 3}

    evalset.write_qrels(path, scores)

    assert path.read_text(encoding="utf-8") == (
        "q1\t0\t9780000000001\t3\nq1\t0\t9780000000003\t0\nq2\t0\t9780000000002\t1\n"
    )
    assert evalset.read_qrels(path) == scores


def test_read_pool_returns_query_and_isbn(tmp_path):
    path = tmp_path / "pool.tsv"
    path.write_text("q1\t9780000000001\tcurrent,target\nq1\t9780000000002\tweighted\n", encoding="utf-8")

    assert evalset.read_pool(path) == [("q1", "9780000000001"), ("q1", "9780000000002")]
