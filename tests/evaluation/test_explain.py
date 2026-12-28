import json
import os
import sys

import pytest
from elasticsearch import Elasticsearch

from book_search.evaluation import explain
from book_search.ingest import load
from book_search.search import query as search_query

TEST_INDEX = "test-books"


def test_select_books_lists_top_with_rank_then_missed_relevant_books():
    judgments = {"a": 3, "x": 2, "y": 3, "z": 1, "w": 0}

    books = explain.select_books(["a", "b"], judgments)

    # 上位は順位つき。上位の外は 2点以上だけを点数の高い順に（1点以下の z・w は出さない）
    assert books == [("a", 1), ("b", 2), ("y", None), ("x", None)]


def test_find_dev_query_returns_dev_query():
    queries = [{"id": "q1", "split": "dev"}, {"id": "q2", "split": "test"}]

    assert explain.find_dev_query(queries, "q1") == {"id": "q1", "split": "dev"}


@pytest.mark.parametrize("qid", ["q2", "q9"])
def test_find_dev_query_rejects_test_or_missing_query(qid):
    queries = [{"id": "q1", "split": "dev"}, {"id": "q2", "split": "test"}]

    with pytest.raises(ValueError, match=qid):
        explain.find_dev_query(queries, qid)


def record(isbn: str, title: str, text: str | None) -> dict:
    collateral = {} if text is None else {"CollateralDetail": {"TextContent": [{"TextType": "03", "Text": text}]}}
    return {
        "summary": {
            "isbn": isbn,
            "title": title,
            "author": "著者",
            "publisher": "出版社",
            "pubdate": "2020",
            "cover": "",
        },
        "onix": collateral,
    }


RECORDS = [
    record("9780000000001", "宇宙の本", "宇宙の星の話を、子どもと一緒に読む。"),
    record("9780000000002", "星の図鑑", "夜空の星座を写真で紹介する。"),
    record("9780000000003", "料理の基本", None),
]


@pytest.fixture
def es(tmp_path, monkeypatch):
    # load は index を削除して作り直すので、開発用の books ではなく専用の index に投入する
    path = tmp_path / "books.jsonl"
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in RECORDS), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["load", "--input", str(path), "--index", TEST_INDEX])
    client = Elasticsearch(os.environ.get("ES_URL", "http://localhost:9200"))
    try:
        load.main()
        yield client
    finally:
        client.indices.delete(index=TEST_INDEX, ignore_unavailable=True)


@pytest.mark.es
def test_contributions_breaks_real_explanation_into_fields_and_terms(es):
    # ES の応答の形を自前で作らず、実物の _explain の木で確かめる（docs/coding-rules.md の「ES をモックしない」）
    res = search_query.explain(es, "宇宙の星", "9780000000001", index=TEST_INDEX)

    contrib = explain.contributions(res["explanation"])
    totals = explain.field_totals(contrib)

    assert set(contrib) == {"title", "description"}
    assert set(contrib["title"]) == {"宇宙", "宙の"}
    assert set(contrib["description"]) == {"宇宙", "宙の", "の星"}
    assert all(value > 0 for terms in contrib.values() for value in terms.values())
    # best_fields なので、本のスコアは最も大きいフィールドの合計
    assert max(totals.values()) == pytest.approx(res["score"])


@pytest.mark.es
def test_contributions_of_unmatched_book_is_empty(es):
    res = search_query.explain(es, "宇宙の星", "9780000000003", index=TEST_INDEX)

    assert explain.contributions(res["explanation"]) == {}
