import json
import os
import sys

import pytest
from elasticsearch import Elasticsearch, NotFoundError

from book_search.ingest import load
from book_search.search import query

TEST_INDEX = "test-books"


def test_build_query_baseline_is_stage1_query():
    # 段階1 の build_query が返していたクエリ（best_fields の既定で、type を書かない）と同じであること
    expected = {"multi_match": {"query": "歴史", "fields": ["title", "author", "publisher", "description"]}}

    assert query.build_query("歴史", "baseline") == expected


def test_build_query_defaults_to_api_config():
    assert query.API_CONFIG in query.CONFIGS
    assert query.build_query("歴史") == query.build_query("歴史", query.API_CONFIG)


def test_build_query_pool_configs_weight_fields_or_use_most_fields():
    assert query.build_query("歴史", "weighted") == {
        "multi_match": {"query": "歴史", "fields": ["title^3", "author^2", "publisher", "description"]}
    }
    assert query.build_query("歴史", "most_fields") == {
        "multi_match": {
            "query": "歴史",
            "fields": ["title", "author", "publisher", "description"],
            "type": "most_fields",
        }
    }


def test_build_query_does_not_share_config_values():
    built = query.build_query("歴史", "baseline")
    built["multi_match"]["fields"].append("isbn")

    assert query.CONFIGS["baseline"]["fields"] == ["title", "author", "publisher", "description"]


def record(isbn: str, title: str, text: str | None) -> dict:
    # load が読む openBD のレコードのうち、投入に使う部分だけを持つ。text が None なら内容紹介の無い書誌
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
    record("9780000000001", "日本の歴史", "古代から近代までの日本の歴史を、史料に基づいてたどる。" * 3),
    record("9780000000002", "機械学習入門", "初学者向けに、機械学習の基礎となる考え方と手法を解説する。" * 3),
    record("9780000000003", "料理の基本", "家庭で作れる料理の基本を、写真つきで一つずつ説明する。" * 3),
    record("9780000000004", "はじめてのPython", None),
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
def test_search_returns_matching_books(es):
    res = query.search(es, "機械学習", size=10, from_=0, index=TEST_INDEX)

    assert res["total"] == 1
    assert [hit["isbn"] for hit in res["hits"]] == ["9780000000002"]
    assert set(res["hits"][0]) == {*query.SOURCE_FIELDS, "score"}


@pytest.mark.es
def test_get_book_returns_book(es):
    book = query.get_book(es, "9780000000002", index=TEST_INDEX)

    assert book["title"] == "機械学習入門"
    assert set(book) == set(query.SOURCE_FIELDS)


@pytest.mark.es
@pytest.mark.parametrize("config", ["weighted", "most_fields"])
def test_search_with_config_returns_matching_books(es, config):
    res = query.search(es, "機械学習", size=10, from_=0, index=TEST_INDEX, config=config)

    assert [hit["isbn"] for hit in res["hits"]] == ["9780000000002"]


@pytest.mark.es
def test_search_returns_book_without_description(es):
    res = query.search(es, "Python", size=10, from_=0, index=TEST_INDEX)

    assert [hit["isbn"] for hit in res["hits"]] == ["9780000000004"]
    assert res["hits"][0]["description"] is None


@pytest.mark.es
def test_get_book_without_description_returns_null_description(es):
    book = query.get_book(es, "9780000000004", index=TEST_INDEX)

    assert book["title"] == "はじめてのPython"
    assert book["description"] is None


@pytest.mark.es
def test_get_book_missing_isbn_is_none(es):
    assert query.get_book(es, "9780000000000", index=TEST_INDEX) is None


@pytest.mark.es
def test_get_book_missing_index_raises(es):
    with pytest.raises(NotFoundError) as e:
        query.get_book(es, "9780000000002", index="test-books-missing")

    assert e.value.error == "index_not_found_exception"


@pytest.mark.es
def test_explain_returns_score_breakdown_of_matching_book(es):
    res = query.explain(es, "機械学習", "9780000000002", index=TEST_INDEX)
    top = query.search(es, "機械学習", size=1, from_=0, index=TEST_INDEX)["hits"][0]

    assert res["matched"] is True
    assert res["score"] == pytest.approx(top["score"])
    assert res["explanation"]["value"] == res["score"]
    assert res["explanation"]["details"]


@pytest.mark.es
def test_explain_of_unmatched_book_is_not_matched(es):
    res = query.explain(es, "機械学習", "9780000000003", index=TEST_INDEX)

    assert res["matched"] is False
    assert res["score"] == 0
