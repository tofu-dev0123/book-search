from book_search.evaluation import targets

QUERIES = [
    {"id": "q1", "type": "title", "query": "合成入門", "intent": "書籍『作って学ぶ 合成入門』そのもの"},
    {"id": "q2", "type": "author", "query": "John Smith", "intent": "John Smith が著者の本"},
]


def book(isbn: str, title: str, author: str, pubdate: str) -> dict:
    # 照合と並べ替えに使う summary の項目だけを持つ合成の書誌
    return {"isbn": isbn, "title": title, "author": author, "pubdate": pubdate}


def test_find_candidates_matches_intent_title_and_author_newest_first():
    summaries = [
        book("1", "作って学ぶ合成入門", "山田,太郎", "2019-05"),
        book("2", "作って学ぶ合成入門 第2版", "山田,太郎", "20240110"),
        book("3", "合成入門", "鈴木,花子", "2020"),
        book("4", "合成の話", "Smith,John", "201801"),
    ]

    found = targets.find_candidates(QUERIES, summaries)

    # q1 は意図の『』の書名で照合するので、クエリだけに一致する「合成入門」（3）は入らない
    assert [b["isbn"] for b in found["q1"]] == ["2", "1"]
    assert [b["isbn"] for b in found["q2"]] == ["4"]
