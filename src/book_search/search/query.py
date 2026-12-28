"""検索クエリの組み立てと実行。

API に依存しない関数として持ち、評価スクリプトからも直接呼べるようにする。
"""

from collections.abc import Callable

from elasticsearch import Elasticsearch, NotFoundError

INDEX = "books"

# 検索対象のフィールド。重み付けは評価セットで測ってから入れる（#12）
SEARCH_FIELDS = ["title", "author", "publisher", "description"]

# レスポンスに含める _source のフィールド
SOURCE_FIELDS = ["isbn", "title", "author", "publisher", "pubdate", "cover", "description"]


def build_query(q: str) -> dict:
    # multi_match の既定（best_fields）を使う。type と重みは並び順だけを変えるので、測ってから変える
    return {"multi_match": {"query": q, "fields": SEARCH_FIELDS}}


# 評価セットのプールを集めるときだけ使うクエリ（docs/evaluation.md の「プールの作り方」）。
# 今の検索と並び方の違う書籍を拾うためのもので、API が使う build_query は変えない
WEIGHTED_FIELDS = ["title^3", "author^2", "publisher", "description"]


def build_weighted_query(q: str) -> dict:
    return {"multi_match": {"query": q, "fields": WEIGHTED_FIELDS}}


def build_most_fields_query(q: str) -> dict:
    return {"multi_match": {"query": q, "fields": SEARCH_FIELDS, "type": "most_fields"}}


def search(
    client: Elasticsearch,
    q: str,
    size: int,
    from_: int,
    index: str = INDEX,
    build: Callable[[str], dict] = build_query,
) -> dict:
    res = client.search(index=index, query=build(q), size=size, from_=from_, source=SOURCE_FIELDS)
    return {
        "total": res["hits"]["total"]["value"],
        "took_ms": res["took"],
        "hits": [{**hit["_source"], "score": hit["_score"]} for hit in res["hits"]["hits"]],
    }


def explain(
    client: Elasticsearch,
    q: str,
    isbn: str,
    index: str = INDEX,
    build: Callable[[str], dict] = build_query,
) -> dict:
    """検索と同じクエリで、1冊のスコアの内訳（_explain）を返す。一致しない本は matched が False・スコアが 0。"""
    res = client.explain(index=index, id=isbn, query=build(q))
    return {"matched": res["matched"], "score": res["explanation"]["value"], "explanation": res["explanation"]}


def get_book(client: Elasticsearch, isbn: str, index: str = INDEX) -> dict | None:
    # _id には ISBN を入れている（ingest/load.py）ので、検索せずに1件を直接取る
    try:
        res = client.get(index=index, id=isbn, source=SOURCE_FIELDS)
    except NotFoundError as e:
        # 書誌がないときも index がないときも 404 になる。書誌がないときだけ本文に found: false が入る
        if isinstance(e.body, dict) and e.body.get("found") is False:
            return None
        raise
    return res["_source"]
