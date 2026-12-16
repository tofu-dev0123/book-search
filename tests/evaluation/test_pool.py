from book_search.evaluation import pool


def test_merge_keeps_each_source_once_per_isbn():
    entries = [("1", "current"), ("2", "current"), ("1", "weighted"), ("1", "current"), ("2", "paraphrase")]

    assert pool.merge(entries) == {"1": ["current", "weighted"], "2": ["current", "paraphrase"]}


def test_edition_title_uses_intent_title_for_title_query():
    query = {"type": "title", "query": "合成入門", "intent": "書籍『作って学ぶ 合成入門』そのもの"}
    target = {"isbn": "1", "title": "作って学ぶ合成入門 第2版", "author": "山田,太郎"}

    assert pool.edition_title(query, target) == "作って学ぶ 合成入門"


def test_edition_title_uses_target_title_for_author_query():
    query = {"type": "author", "query": "山田太郎", "intent": "山田太郎が著者の本"}
    target = {"isbn": "1", "title": "合成の本", "author": "山田,太郎"}

    assert pool.edition_title(query, target) == "合成の本"


def test_find_editions_returns_other_editions_by_same_author():
    target = {"isbn": "1", "title": "合成の本", "author": "山田,太郎"}
    summaries = [
        target,
        {"isbn": "2", "title": "合成の本 文庫版", "author": "山田,太郎"},
        {"isbn": "3", "title": "合成の本", "author": "鈴木,花子"},
    ]

    assert pool.find_editions({"q1": (target, "合成の本")}, summaries) == {"q1": ["2"]}


def test_to_lines_sorts_by_query_and_isbn():
    lines = pool.to_lines({"q2": {"9": ["current"]}, "q1": {"5": ["weighted"], "3": ["current", "target"]}})

    assert lines == ["q1\t3\tcurrent,target\n", "q1\t5\tweighted\n", "q2\t9\tcurrent\n"]
