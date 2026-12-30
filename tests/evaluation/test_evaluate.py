import json
import os
import sys

import pytest
from elasticsearch import Elasticsearch

from book_search.evaluation import evaluate
from book_search.ingest import load

TEST_INDEX = "test-books"

QUERIES = [
    {"id": "q1", "split": "dev", "type": "topic", "query": "歴史"},
    {"id": "q2", "split": "test", "type": "title", "query": "機械学習"},
    {"id": "q3", "split": "dev", "type": "title", "query": "料理"},
]


def test_select_queries_keeps_only_split():
    assert [q["id"] for q in evaluate.select_queries(QUERIES, "dev")] == ["q1", "q3"]
    assert [q["id"] for q in evaluate.select_queries(QUERIES, "test")] == ["q2"]


def test_score_queries_returns_ndcg_and_judged_per_query():
    run = {"q1": ["a", "x"], "q3": ["b"]}
    qrels = {("q1", "a"): 3, ("q1", "c"): 0, ("q3", "b"): 0, ("q3", "d"): 2}

    rows = evaluate.score_queries(evaluate.select_queries(QUERIES, "dev"), run, qrels)

    assert [(r["id"], r["type"], r["ndcg"], r["judged"]) for r in rows] == [
        ("q1", "topic", 1.0, 0.5),
        ("q3", "title", 0.0, 1.0),
    ]


def test_score_queries_raises_when_run_lacks_query():
    with pytest.raises(ValueError, match="q3"):
        evaluate.score_queries(evaluate.select_queries(QUERIES, "dev"), {"q1": ["a"]}, {("q1", "a"): 3})


def test_score_queries_raises_with_query_id_when_no_relevant_book():
    with pytest.raises(ValueError, match="q1"):
        evaluate.score_queries(QUERIES[:1], {"q1": ["a"]}, {("q1", "a"): 0})


def test_summarize_by_type_averages_in_type_order():
    rows = [
        {"type": "topic", "ndcg": 0.2, "judged": 1.0},
        {"type": "title", "ndcg": 0.5, "judged": 1.0},
        {"type": "topic", "ndcg": 0.4, "judged": 0.5},
    ]

    summary = evaluate.summarize_by_type(rows)

    assert [(s["type"], s["count"]) for s in summary] == [("title", 1), ("topic", 2)]
    assert summary[1]["ndcg"] == pytest.approx(0.3)
    assert summary[1]["judged"] == pytest.approx(0.75)


def record(isbn: str, title: str) -> dict:
    return {
        "summary": {
            "isbn": isbn,
            "title": title,
            "author": "著者",
            "publisher": "出版社",
            "pubdate": "2020",
            "cover": "",
        },
        "onix": {},
    }


RECORDS = [
    record("9780000000001", "日本の歴史"),
    record("9780000000002", "機械学習入門"),
    record("9780000000003", "世界の歴史"),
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
def test_collect_run_returns_ranked_hits_per_query(es):
    run = evaluate.collect_run(es, QUERIES, index=TEST_INDEX)

    assert set(run) == {"q1", "q2", "q3"}
    assert sorted(isbn for isbn, _ in run["q1"]) == ["9780000000001", "9780000000003"]
    assert [isbn for isbn, _ in run["q2"]] == ["9780000000002"]
    assert run["q3"] == []
    scores = [score for _, score in run["q1"]]
    assert scores == sorted(scores, reverse=True)


@pytest.mark.es
def test_collect_run_uses_given_config(es):
    run = evaluate.collect_run(es, QUERIES[:1], index=TEST_INDEX, config="most_fields")

    assert sorted(isbn for isbn, _ in run["q1"]) == ["9780000000001", "9780000000003"]
